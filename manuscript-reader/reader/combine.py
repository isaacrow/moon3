"""Two readers and a sense of the language, choosing between readings of a line.

Each reader proposes several readings. Every proposal is scored by both readers and by a letter-sequence
model, with weights tuned on the validation manuscripts.   python -m reader.combine lm | tune | exam
"""
from . import ROOT
import argparse
import collections
import json
import math
import pickle
import time

import numpy as np
import torch

from .text import MARKS, clean, distance, skeleton, visual

LM, WEIGHTS = ROOT / "models/mine/letters.pkl", ROOT / "models/mine/combine.json"
ORDER = 7


class Letters:
    """Letter n-grams with Witten-Bell smoothing."""

    def __init__(self, n=ORDER):
        self.n, self.c = n, collections.defaultdict(int)            # (context + letter) and context totals / kinds
        self.t, self.k = collections.defaultdict(int), collections.defaultdict(int)

    def learn(self, line):
        s = "\x02" * (self.n - 1) + line + "\x03"
        for i in range(self.n - 1, len(s)):
            for o in range(self.n):
                h, w = s[i - o:i], s[i - o:i + 1]
                if not self.c[w]:
                    self.k[h] += 1
                self.c[w] += 1
                self.t[h] += 1

    def freeze(self):
        """Drop long contexts seen once; plain dicts load faster."""
        self.c = {w: v for w, v in self.c.items() if v > 1 or len(w) <= 4}
        self.t, self.k = ({h: v for h, v in d.items() if len(h) <= 3 or self.t[h] > 1} for d in (self.t, self.k))
        return self

    def p(self, h, x):
        p = 1 / 200
        for o in range(len(h) + 1):
            g = h[len(h) - o:]
            t = self.t.get(g)
            if not t:
                break
            k = self.k[g]
            p = (self.c.get(g + x, 0) + k * p) / (t + k)
        return p

    def score(self, line):
        s = "\x02" * (self.n - 1) + line + "\x03"
        return sum(math.log(self.p(s[i - self.n + 1:i], s[i])) for i in range(self.n - 1, len(s)))


def plain(s):
    return clean(MARKS.sub("", s))


def learn_letters():
    from .catalog import PICS, split_of
    from .pack import PACK
    m, n = Letters(), 0
    for s in ("mine", "arams", "openiti", "amidda", "muharaf"):
        f = PACK / f"{s}.jsonl"
        if f.exists():
            for r in map(json.loads, open(f, encoding="utf-8")):
                if r["split"] == "train" and r.get("lang") not in ("ota", "urd"):
                    for _ in range(2 if s == "mine" else 1):
                        m.learn(plain(r["t"]))
                    n += len(r["t"])
    import re
    for row in open(PICS / "all_manuscripts.jsonl", encoding="utf-8-sig"):
        r = json.loads(row)
        if split_of(r["call_number"]) != "train":
            continue
        for fl in r["fields"]:
            for k, v in fl.get("subfields") or []:
                if fl["tag"] in ("500", "245", "505", "520") and len(v) > 25:
                    v = plain(re.sub(r"^[^:]{0,40}:\s*|[^\w\s]", " ", v))
                    m.learn(v)
                    n += len(v)
    m.freeze()
    LM.parent.mkdir(parents=True, exist_ok=True)
    pickle.dump((m.n, m.c, m.t, m.k), open(LM, "wb"), protocol=5)
    print("letters learned from", n, "letters;", len(m.c), "sequences")


def load_letters():
    m = Letters()
    m.n, m.c, m.t, m.k = pickle.load(open(LM, "rb"))
    return m


def proposals(lp, codec, beam=12, keep=8):
    """Prefix beam search on (T, C) log-probabilities -> label tuples, best first."""
    p = lp.exp().numpy()
    beams = {(): (1.0, 0.0)}
    for t in range(len(p)):
        row = p[t]
        if row[0] > .9995:
            beams = {b: (x + y, 0.0) for b, (x, y) in beams.items()}
            continue
        top = [int(c) for c in np.argpartition(-row, 5)[:6] if c and row[c] > 1e-3]
        new = collections.defaultdict(lambda: [0.0, 0.0])
        for b, (x, y) in beams.items():
            e = new[b]
            e[0] += (x + y) * row[0]
            if b:
                e[1] += y * row[b[-1]]
            for c in top:
                f = new[b + (c,)]
                f[1] += (x if b and b[-1] == c else x + y) * row[c]
        best = sorted(new.items(), key=lambda v: -(v[1][0] + v[1][1]))[:beam]
        z = sum(v[0] + v[1] for _, v in best) or 1
        beams = {b: (v[0] / z, v[1] / z) for b, v in best}
    return sorted(beams, key=lambda b: -sum(beams[b]))[:keep]


def to_text(labels, codec):
    return visual("".join(codec.l2c_single.get(i, "") for i in labels)).strip()


def ctc_scores(lp, texts, codec):
    c2l = {k: v[0] for k, v in codec.c2l.items() if len(v) == 1}
    y = [[c2l[c] for c in visual(t) if c in c2l] or [1] for t in texts]
    n = len(texts)
    l = torch.nn.functional.ctc_loss(lp[:, None].expand(-1, n, -1), torch.tensor([v for a in y for v in a]),
                                     torch.full((n,), len(lp)), torch.tensor([len(a) for a in y]), reduction="none", zero_infinity=False)
    miss = torch.tensor([sum(c not in c2l for c in t) for t in texts]) * 6.0
    return (-(l + miss)).clamp(min=-1e4).tolist()


def table(lps, codecs, lm):
    """One line -> its proposals with (score of each reader, language, length)."""
    seen = {}
    for lp, cd in zip(lps, codecs):
        for b in proposals(lp, cd):
            seen.setdefault(to_text(b, cd))
    texts = [t for t in seen if t] or [""]
    cols = [ctc_scores(lp, texts, cd) for lp, cd in zip(lps, codecs)]
    return texts, np.array([*cols, [lm.score(plain(t)) if t else -50 for t in texts], [len(t) for t in texts]]).T


def _val(split, readers, limit=None):
    """Own lines of a split (labels from the catalogue), with every reader's scores."""
    import io
    from PIL import Image
    from .pack import PACK
    from .train import load
    rows = load("mine", split)[:limit]
    f, lm, out = open(PACK / "mine.bin", "rb"), load_letters(), []
    ims = []
    for r in rows:
        f.seek(r["o"])
        ims.append(Image.open(io.BytesIO(f.read(r["s"]))).convert("L"))
    L = [rec.log_probs(ims, 24) for rec in readers]
    for i, r in enumerate(rows):
        lps = [l[i] for l in L]
        t, S = table(lps, [x.codec for x in readers], lm)
        ref = skeleton(r["t"])
        out.append((S, np.array([distance(skeleton(x), ref) for x in t]), len(ref),
                    [distance(skeleton(x.decode(lp)[0]), ref) for x, lp in zip(readers, lps)]))
    return out


def rate(T, w):
    return sum(d[int(np.argmax(S @ w))] for S, d, _, _ in T) / sum(n for _, _, n, _ in T)


def open_two():
    from .core import open_reader
    d = ROOT / "models/mine"
    return [open_reader(p) for p in (d / "big.pt", d / "small.pt") if p.exists()]


def tune():
    t = time.time()
    R = open_two()
    T = _val("val", R)
    k, tot = len(R), sum(x[2] for x in T)
    alone = [sum(x[3][i] for x in T) / tot for i in range(k)]
    best = (min(alone), None)
    for b in ((0, .25, .5, .75, 1) if k > 1 else (0,)):
        for a in (0, .1, .2, .3, .4, .5, .7):
            for c in (0, .3, .6, 1, 1.5):
                w = np.array(([1 - b, b] if k > 1 else [1]) + [a, c])
                e = rate(T, w)
                if e < best[0] - 1e-6:
                    best = (e, w.tolist())
    oracle = sum(x[1].min() for x in T) / tot
    print(f"val lines {len(T)}: alone {[f'{x:.2%}' for x in alone]} together {best[0]:.2%} weights {best[1]} best possible choice {oracle:.2%} ({time.time() - t:.0f}s)")
    WEIGHTS.write_text(json.dumps(dict(weights=best[1], alone=alone, together=best[0], readers=[r.name for r in R])))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["lm", "tune"])
    dict(lm=learn_letters, tune=tune)[ap.parse_args().what]()

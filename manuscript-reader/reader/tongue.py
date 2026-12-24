"""Which language is a page or a line in: Arabic, Persian or Ottoman Turkish?

Letter groups of three, learned from transcribed lines and typed Arabic books. Misread letters do little harm, because the
training lines get reading mistakes too.      python -m reader.tongue      learn, then test on lines kept aside
"""
from . import ROOT
import collections
import json
import math
import pickle
import random
import re

from .text import FOLD, MARKS

FILE = ROOT / "models/mine/tongue.pkl"
NAMES = ("ar", "fa", "tr")
OF = {"ara": "ar", "fas": "fa", "ota": "tr"}


def plain(s):
    s = MARKS.sub("", s or "").translate(FOLD)
    return " " + re.sub(r"[\W\d_]+", " ", s).strip() + " "


def grams(s):
    s = plain(s)
    return [s[i:i + n] for n in (2, 3, 4) for i in range(len(s) - n + 1)]


def garble(s, r, rate=.12):
    out = []
    for c in s:
        x = r.random()
        out.append("" if x < rate / 4 else r.choice("ابتجحدرسصطعفقكلمنهوي") if x < rate and c != " " else c)
    return "".join(out)


def rows(split):
    from .pack import PACK
    for r in map(json.loads, open(PACK / "openiti.jsonl", encoding="utf-8")):
        if r["lang"] in OF and (r["split"] == "train") == (split == "train"):
            yield OF[r["lang"]], r["t"]
    if (PACK / "hpmd.jsonl").exists():
        for r in map(json.loads, open(PACK / "hpmd.jsonl", encoding="utf-8")):
            if (r["split"] == "train") == (split == "train"):
                yield "fa", r["t"]


def learn():
    r, c = random.Random(1), {k: collections.Counter() for k in NAMES}
    for k, t in rows("train"):
        for s in (t, garble(t, r)):
            c[k].update(grams(s))
    all_ = collections.Counter()
    for x in c.values():
        all_.update(x)
    keep = [g for g, n in all_.items() if n >= 4]
    tot = {k: sum(c[k][g] for g in keep) + .3 * len(keep) for k in NAMES}
    w = {g: tuple(round(math.log((c[k][g] + .3) / tot[k]), 3) for k in NAMES) for g in keep}
    FILE.write_bytes(pickle.dumps(w, protocol=5))
    return w


_w = None


def tell(text):
    """-> (language, how much better it fits than the next, per letter)"""
    global _w
    if _w is None:
        _w = pickle.loads(FILE.read_bytes())
    s = [0.0, 0.0, 0.0]
    g = [x for x in grams(text) if x in _w]
    for x in g:
        for i, v in enumerate(_w[x]):
            s[i] += v
    o = sorted(range(3), key=lambda i: -s[i])
    return NAMES[o[0]], round((s[o[0]] - s[o[1]]) / max(1, len(g)), 3)


def main():
    global _w
    _w = learn()
    print(len(_w), "letter groups")
    r, T = random.Random(2), collections.defaultdict(list)
    for k, t in rows("test"):
        T[k].append(garble(t, r))
    for size in (1, 6):
        m = collections.Counter()
        for k, v in T.items():
            for i in range(0, len(v) - size + 1, size):
                m[k, tell(" ".join(v[i:i + size]))[0]] += 1
        print(size, "lines:", {k: f"{m[k, k] / sum(n for (a, _), n in m.items() if a == k):.1%}" for k in NAMES}, dict(m))


if __name__ == "__main__":
    main()

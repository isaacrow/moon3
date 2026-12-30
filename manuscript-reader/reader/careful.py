"""The careful reading: every line is looked at in several widths, and the readings vote.

The same letter stretched a little gives the reader a second look. Each look proposes a reading; every proposal is
scored by all looks together and by which letters usually follow which. The weights are tuned on the pages kept
aside for choices.      python -m reader.careful tune | check
"""
from . import ROOT, quiet
import json
import sys

import numpy as np
import torch
from PIL import Image

LOOKS = (1., 1.06, 1.14, 1.22, 1.3)
WEIGHTS = ROOT / "models/mine/careful.json"
_m = {}


def letters():
    if "lm" not in _m:
        from .combine import load_letters
        _m["lm"] = load_letters()
    return _m["lm"]


def weights():
    try:
        w = json.loads(WEIGHTS.read_text())
        return float(w["language"]), float(w["length"])
    except (OSError, ValueError, KeyError, TypeError):
        return .5, 1.


def stretched(im, by):
    return im if by == 1 else im.resize((max(8, round(im.width * by)), im.height), Image.LANCZOS)


def proposals(rec, crops, bs=16):
    """-> per line [(text, confidence, chars, score of all looks, language, length)]; the first is the plain reading"""
    from .combine import ctc_scores, plain
    crops = [c.convert("L") for c in crops]
    P = [rec.log_probs([stretched(c, s) for c in crops], bs) for s in LOOKS]
    lm, out = letters(), []
    for i in range(len(crops)):
        looks, seen = [p[i] for p in P], {}
        T = len(looks[0])
        for lp in looks:
            t, p, ch = rec.decode(lp)
            if t not in seen:
                k = T / max(1, len(lp))                              # back to the places on the line as it is
                seen[t] = (t, p, ch if k == 1 else [[c, a * k, (b + 1) * k - 1, q] for c, a, b, q in ch])
        texts = list(seen)
        if len(texts) == 1:
            out.append([(*seen[texts[0]], 0., 0., 0)])
            continue
        votes = np.mean([ctc_scores(lp, [x or " " for x in texts], rec.codec) for lp in looks], 0)
        out.append([(*seen[t], float(v), lm.score(plain(t)) if t else -50., len(t)) for t, v in zip(texts, votes)])
    return out


def choose(L, w):
    return max(range(len(L)), key=lambda i: L[i][3] + w[0] * L[i][4] + w[1] * L[i][5])


def both(rec):
    from . import together
    return together.fits(rec)


def read(rec, crops, bs=16):
    """Like Recognizer.read, slower and with fewer mistakes. Both readers look, if both are here and this is no lesson on one hand."""
    if not crops:
        return []
    from . import together
    if together.fits(rec):
        try:
            return together.read(crops, 8, rec=rec)
        except (torch.cuda.OutOfMemoryError, MemoryError):           # the card is busy with something else: the way with one reader needs less
            torch.cuda.empty_cache()
    quiet.hold()
    w = weights()
    return [L[choose(L, w)][:3] for L in proposals(rec, crops, bs)]


def lines(skip=0, n=900):
    """Lines of known text from the pages kept aside for choices, in a fixed order."""
    import io
    import random
    from .pack import PACK
    from .train import load
    rows = load("mine", "val") + load("matched", "val")
    random.Random(1).shuffle(rows)
    rows, ims = rows[skip:skip + n], []
    F = {}
    for r in rows:
        f = F.setdefault(r["src"], open(PACK / f"{r['src']}.bin", "rb"))
        f.seek(r["o"])
        ims.append(Image.open(io.BytesIO(f.read(r["s"]))).convert("L"))
    return rows, ims


DOUBT = .8


def page(rec, key, ims, always=False):
    """Reads a page; if the reader doubts it, reads it again carefully. -> (lines, was it read carefully)"""
    from . import together
    if not always and not together.fits(rec):
        out = rec.read(ims, 16)
        p = [p for t, p, _ in out if len(t) > 5]
        if not p or sum(p) / len(p) >= DOUBT:
            return out, False
    return read(rec, ims), True


def doubtful(most=.8):
    """Carefully reads every page the reader doubts, the most doubtful first. Training waits meanwhile."""
    import os
    import time
    from . import index
    from .core import open_reader
    from .harvest import page_crops
    os.environ.pop("READER_BACKGROUND", None)                       # this step is what training waits for
    rec, c, t, n = open_reader(), index.connect(), time.time(), 0
    now = index.stamp(rec)
    todo = c.execute("select page from page where conf<? and model not in (?,?) order by conf", (most, now + "+", now + "++")).fetchall()
    print(len(todo), "doubtful pages", flush=True)
    for k, in todo:
        quiet.please(45)
        try:
            ims = page_crops(k)[2]
        except (OSError, ValueError) as e:
            print("skipped", k, e, flush=True)
            continue
        index.save(c, rec, k, ims, read(rec, ims), careful=True)
        n += 1
        if n % 50 == 0:
            print(f"{n}/{len(todo)} {time.time() - t:.0f}s", flush=True)
    print("done", n, f"{time.time() - t:.0f}s", flush=True)


def main():
    import time
    from .core import open_reader
    from .text import distance, skeleton
    if sys.argv[1] == "pages":
        return doubtful()
    tune, rec = sys.argv[1] == "tune", open_reader()
    rows, ims = lines(0 if tune else 900, 900 if tune else 1500)
    if not tune:                                                    # nothing from the pages the weights were tuned on
        used = set(sorted({r["page"] for r in lines(0, 900)[0]})[::2])
        keep = [i for i, r in enumerate(rows) if r["page"] not in used]
        rows, ims = [rows[i] for i in keep], [ims[i] for i in keep]
    t = time.time()
    P = [L for i in range(0, len(ims), 60) for L in proposals(rec, ims[i:i + 60], 24)]
    print(len(rows), "lines", round(time.time() - t, 1), "s")
    E = [[distance(skeleton(x[0]), skeleton(r["t"])) for x in L] for L, r in zip(P, rows)]
    n = [len(skeleton(r["t"])) for r in rows]
    pages = sorted({r["page"] for r in rows})
    half = set(pages[::2])
    A = [i for i, r in enumerate(rows) if r["page"] in half]
    B = [i for i, r in enumerate(rows) if r["page"] not in half]
    rate = lambda ix, w: 100 * sum(E[i][choose(P[i], w) if w else 0] for i in ix) / sum(n[i] for i in ix)
    if tune:
        grid = [(a, b) for a in (0, .1, .2, .35, .5, .75, 1, 1.5) for b in (0, .5, 1, 2, 3, 4, 6)]
        w = min(grid, key=lambda w: rate(A, w))
        print("weights", w, "on the half it was tuned on", round(rate(A, None), 2), "->", round(rate(A, w), 2), " on the other half", round(rate(B, None), 2), "->", round(rate(B, w), 2))
        print("votes alone", round(rate(B, (0, 0)), 2), " best possible", round(100 * sum(min(E[i]) for i in B) / sum(n[i] for i in B), 2))
        WEIGHTS.write_text(json.dumps(dict(language=w[0], length=w[1])))
    else:
        w = weights()
        every = A + B
        print("lines never used for tuning:", round(rate(every, None), 2), "->", round(rate(every, w), 2))
        ch = [i for i in every if choose(P[i], w)]
        for s in ("mine", "matched"):
            ix = [i for i in every if rows[i]["src"] == s]
            print(s, len(ix), "lines", round(rate(ix, None), 2), "->", round(rate(ix, w), 2))
        sure = [i for i in every if P[i][0][1] < .85]
        print("doubtful lines", len(sure), round(rate(sure, None), 2), "->", round(rate(sure, w), 2))
        print("lines changed", len(ch), "better", sum(E[i][choose(P[i], w)] < E[i][0] for i in ch), "worse", sum(E[i][choose(P[i], w)] > E[i][0] for i in ch))


if __name__ == "__main__":
    main()

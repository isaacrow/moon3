"""Looks through the lessons themselves: python -m reader.check

A typed book is not the manuscript. Where the reader is sure of a line and yet reads something quite different from
its label, the label is wrong and the line is left out of training. Lines whose label fits but where the reader slips
on single letters are the ones it learns most from; they come up twice as often.
-> data/packed/checked.json {source: {"page/line": weight}}
"""
from . import ROOT
import difflib
import io
import json
import time

from PIL import Image

from .pack import PACK
from .text import distance, skeleton

OUT = PACK / "checked.json"


def weight(read, sure, label):
    """0: wrong label. 2: right label, a few letters misread. 1: the rest."""
    a, b = skeleton(read), skeleton(label)
    if not b:
        return 0
    e = distance(a, b) / max(len(a), len(b))
    if e <= .03:
        return 1
    # whole words that are only on one side: the book has other words here than the page
    gap = max([max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, False).get_opcodes() if op != "equal"], default=0)
    if gap >= 6 and sure > .8 or e > .45 or e > .25 and sure > .88:
        return 0
    return 2 if e <= .22 and gap <= 3 else 1


def main(only=("mine", "matched")):
    from . import quiet
    from .core import open_reader
    from .train import load
    rec, out, t = open_reader(), {}, time.time()
    for s in only:
        rows, W = load(s, "train"), {}
        f = open(PACK / f"{s}.bin", "rb")
        rows.sort(key=lambda r: r["w"])
        for i in range(0, len(rows), 256):
            quiet.hold()
            R, ims = rows[i:i + 256], []
            for r in R:
                f.seek(r["o"])
                ims.append(Image.open(io.BytesIO(f.read(r["s"]))).convert("L"))
            for r, (x, p, _) in zip(R, rec.read(ims, 48)):
                if (w := weight(x, p, r["t"])) != 1:
                    W[f"{r['page']}/{r['line']}"] = w
        n = [list(W.values()).count(k) for k in (0, 2)]
        print(s, len(rows), "lines; left out", n[0], "more practice", n[1], f"{time.time() - t:.0f}s", flush=True)
        out[s] = W
    p = OUT.with_suffix(".part")
    p.write_text(json.dumps(out))
    p.replace(OUT)


if __name__ == "__main__":
    main()

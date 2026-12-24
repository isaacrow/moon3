"""Let the reader label the collection's remaining lines, keeping only readings it is sure of.

python -m reader.pseudo [--second models/mine/other.pt]
With a second reader, a line is kept only where both agree (at most 10% of letters differ).
Never touches validation or test manuscripts.
"""
from . import ROOT
import argparse
import json
import time

from .catalog import records
from .core import open_reader
from .harvest import PAGES, page_crops, key_of
from .pack import PACK, Packer
from .text import cer, skeleton


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", default=None)
    ap.add_argument("--second", default=None)
    ap.add_argument("--sure", type=float, default=.9)
    ap.add_argument("--differ", type=float, default=.1)
    a = ap.parse_args()
    one, two = open_reader(a.first), open_reader(a.second) if a.second else None
    known = {(r["page"], r["line"]) for s in ("mine", "corrections") if (PACK / f"{s}.jsonl").exists()
             for r in map(json.loads, open(PACK / f"{s}.jsonl", encoding="utf-8"))}
    p, seen, t, n = Packer("pseudo"), 0, time.time(), 0
    for r in records():
        if r["split"] != "train":
            continue
        for i in range(len(r["files"])):
            k = key_of(r, i)
            if not (PAGES / f"{k}.json").exists():
                continue
            _, raw, ims = page_crops(k)
            use = [j for j, im in enumerate(ims) if im.width >= 300 and (k, j) not in known]
            if not use:
                continue
            A = one.read([ims[j] for j in use], 24)
            B = two.read([ims[j] for j in use], 24) if two else [None] * len(use)
            for j, x, y in zip(use, A, B):
                seen += 1
                s = skeleton(x[0])
                if len(s) < 12 or x[1] < a.sure or (y and cer(skeleton(y[0]), s) > a.differ):
                    continue
                p.add(raw[j], ims[j].width, x[0], "train", page=k, line=j, sure=round(x[1], 3))
        n += 1
        if n % 500 == 0:
            print(n, "manuscripts", p.n, "of", seen, "lines kept", f"{time.time() - t:.0f}s", flush=True)
    kept = p.n
    p.close()
    print("kept", kept, "of", seen, f"{time.time() - t:.0f}s")


if __name__ == "__main__":
    main()

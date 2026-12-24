"""Make the best single reader the one everything uses.  python -m reader.promote"""
import random
import shutil

import torch

from .core import BEST_MODEL, open_reader
from .train import evaluate, fmt, load, score


def main():
    val = []
    for s in ("mine", "matched", "muharaf", "arams", "openiti", "amidda"):
        v = load(s, "val")
        random.Random(0).shuffle(v)
        val += v[:1500 if s in ("mine", "matched") else 500]
    got = {}
    for n in ("small", "big", "best"):
        f = BEST_MODEL.with_name(f"{n}.pt")
        if f.exists():
            r = evaluate(open_reader(f), val)
            own = [r[k] for k in ("mine", "matched") if k in r]
            got[f] = sum(own) / len(own)            # the user's manuscripts decide
            print(n, fmt(r), flush=True)
            torch.cuda.empty_cache()
    if got:
        w = min(got, key=got.get)
        if w != BEST_MODEL:
            shutil.copy2(w, BEST_MODEL.with_suffix(".tmp"))
            BEST_MODEL.with_suffix(".tmp").replace(BEST_MODEL)
        print("in use now:", w.stem)


if __name__ == "__main__":
    main()

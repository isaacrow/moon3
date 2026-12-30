"""Is the newly trained large reader better? Both read the held-back manuscripts, which neither learned from; the new one
takes over only if it wins, and the earlier one is kept as big-before.pt.     python -m reader.better [new file]"""
import shutil
import sys
import time

import torch

from . import ROOT
from .core import BEST_MODEL, dump, open_reader

NOW = BEST_MODEL.with_name("big.pt")


def wins(old, new):
    """{passage: letters wrong} of each -> clearly fewer wrong letters, and on more pages than it lost"""
    k = [x for x in old if x in new and min(old[x], new[x]) <= .5]          # the passage is on the photo
    if not k:
        return False, 0, 0, 0, 0
    a, b = (sum(d[x] for x in k) / len(k) for d in (old, new))
    up, down = sum(new[x] < old[x] for x in k), sum(new[x] > old[x] for x in k)
    return a - b >= .001 and up > down, a, b, up, down


def main(new="models/mine/big-next.pt"):
    from .exam import passages
    f = ROOT / new
    if not f.exists() or f.read_bytes() == NOW.read_bytes():
        return print("the training found nothing better: the reader stays as it is", flush=True)
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(.4)
    got = {}
    for n, p in (("old", NOW), ("new", f)):
        got[n] = {k: v[0] for k, v in passages(open_reader(p), "test").items()}
        torch.cuda.empty_cache()
        time.sleep(20)                                                       # this computer goes off when it works too hard for too long
    ok, a, b, up, down = wins(got["old"], got["new"])
    dump(dict(better=ok, before=round(a, 4), after=round(b, 4), pages_better=up, pages_worse=down), ROOT / "data/better.json")
    print(f"letters wrong: {a:.2%} before, {b:.2%} after; better on {up} passages, worse on {down}", flush=True)
    if ok:
        shutil.copy2(NOW, NOW.with_name("big-before.pt"))
        shutil.copy2(f, NOW.with_suffix(".tmp"))
        NOW.with_suffix(".tmp").replace(NOW)
    print("the new reader is in use" if ok else "the earlier reader stays", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:2])

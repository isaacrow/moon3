"""The two readers, the fast one and the large one, on the same page: what each reads, and where they differ.

python -m reader.two      both on the held-back manuscripts, into data/two.json (neither reader learned from these)
"""
import json
import time
from difflib import SequenceMatcher

from . import ROOT
from .core import BEST_MODEL, dump, open_reader
from .text import skeleton

FILES = dict(fast=BEST_MODEL.with_name("small.pt"), large=BEST_MODEL.with_name("big.pt"))
KEPT = ROOT / "cache/two"
_c = {}


def ready():
    return all(f.exists() for f in FILES.values())


def reader(name):
    v = FILES[name].stat().st_mtime
    if _c.get(name, (0,))[0] != v:
        _c[name] = (v, open_reader(FILES[name]))
    return _c[name][1]


def words(a, b):
    """Two readings of one line -> each as [[word, differs]]"""
    A, B = a.split(), b.split()
    X, Y = [[w, True] for w in A], [[w, True] for w in B]
    for i, j, n in SequenceMatcher(None, [skeleton(w) or w for w in A], [skeleton(w) or w for w in B], autojunk=False).get_matching_blocks():
        for k in range(n):
            X[i + k][1] = Y[j + k][1] = False
    return X, Y


def page(key, crops):
    """-> {fast: [text of each line], large: [...]}; kept, so a page is read twice only once"""
    f, v = KEPT / f"{key}.json", [int(FILES[n].stat().st_mtime) for n in FILES] + [len(crops)]
    if f.exists() and (d := json.loads(f.read_text(encoding="utf-8")))["v"] == v:
        return d["read"]
    import torch
    got = {n: [t for t, _, _ in reader(n).read(crops, 8)] for n in FILES}
    torch.cuda.empty_cache()                                         # give the room back to whoever needs it next
    KEPT.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dict(v=v, read=got), ensure_ascii=False), encoding="utf-8")
    return got


def scores():
    f = ROOT / "data/two.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def main():
    from .exam import passages, summary
    per, took = {}, {}
    for n in FILES:
        t = time.time()
        per[n] = passages(reader(n), "test")
        took[n] = round(time.time() - t)
        print(n, summary(per[n]), f"{took[n]}s", flush=True)
    there = {k for k in per["fast"] if min(per[n][k][0] for n in per) <= .5}      # the passage is on the photo
    better = {n: sum(per[n][k][0] < min(per[m][k][0] for m in per if m != n) for k in there) for n in per}
    out = dict(readers={n: summary(per[n], there) for n in per}, better=better, pages=len(there), took=took,
               by_script={s: {n: summary(per[n], {k for k in there if per[n][k][1] == s}) for n in per} for s in ("naskh", "nastaliq")})
    print(json.dumps(out, indent=1))
    dump(out, ROOT / "data/two.json")


if __name__ == "__main__":
    main()

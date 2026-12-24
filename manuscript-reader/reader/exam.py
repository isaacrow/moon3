"""Honest test on manuscripts the reader never learned from.  python -m reader.exam [--split test]

For every held-back page with a catalogued opening passage: read the whole page, find the passage,
count wrong letters. No page is dropped for being hard, so photos that do not show the opening
(covers, wrong leaf) count as failures for every model alike.
"""
from . import ROOT
import argparse
import json
import statistics as S

from .align import locate
from .catalog import records
from .core import BEST_MODEL, Recognizer, dump, open_reader
from .harvest import PAGES, page_crops
from .pack import PACK
from .text import skeleton


def passages(rec, split):
    out = {}
    for r in records():
        if r["split"] != split or not r["opening"] or not r["files"] or not (PAGES / f"{r['id']}.json").exists():
            continue
        ims = page_crops(r["id"])[2]
        hay = skeleton(" ".join(t for t, _, _ in rec.read(ims, 24)))
        need = [skeleton(p) for p in r["opening"]]
        e = sum(locate(n, hay)[0] if hay else len(n) for n in need) / sum(map(len, need))
        out[r["id"]] = (min(1, e), r["script"])
    return out


def summary(d, keep=None):
    v = [e for k, (e, _) in d.items() if keep is None or k in keep]
    return dict(pages=len(v), mean=round(S.mean(v), 4), median=round(S.median(v), 4), good=round(sum(x <= .2 for x in v) / len(v), 4))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    a = ap.parse_args()
    from .train import evaluate, load
    base = Recognizer()
    ms = {"before": base}
    if BEST_MODEL.exists():
        ms["after"] = open_reader()
    pub = [r for s in ("muharaf", "arams", "openiti", "amidda", "agapet", "hpmd") for r in load(s, a.split)[::3]]
    res, per = {}, {}
    for n, rec in ms.items():
        per[n] = passages(rec, a.split)
        res[n] = dict(mine=summary(per[n]), public=evaluate(rec, pub),
                      by_script={s: summary(per[n], {k for k, (_, x) in per[n].items() if x == s}) for s in ("naskh", "nastaliq")})
    # pages where either model proves the passage is really on the photo
    there = {k for k in per["before"] if min(per[n][k][0] for n in per) <= .5}
    for n in ms:
        res[n]["passage_present"] = summary(per[n], there)
    print(json.dumps(res, indent=1))
    dump(res, ROOT / f"runs/{a.split}.json")
    dump(per, ROOT / f"runs/{a.split}-pages.json")


if __name__ == "__main__":
    main()

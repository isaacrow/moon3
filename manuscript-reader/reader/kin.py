"""Pages in similar handwriting.  python -m reader.kin   (after reader.hands, which stores the page features)

The catalogue names the copyist of about 1,700 manuscripts ("الناسخ : ..."). A projection learns what stays the same
within one copyist or one bound volume and differs between them. The test: given a page by a named copyist, does the
search find the same name in a DIFFERENT volume? Copyists are tested in five turns, each time by a projection that
never saw them.
"""
from . import ROOT
import json
import re

import numpy as np

from .text import skeleton

COPYIST = re.compile(r"\s*(?:ال)?ناسخ\s*[:：]\s*(.+)|\s*نسخ\s*[:：]\s*(.+)")


def copyists():
    """manuscript id -> copyist's name as catalogued"""
    from .catalog import PICS
    out = {}
    with open(PICS / "all_manuscripts.jsonl", encoding="utf-8-sig") as f:
        for l in f:
            r = json.loads(l)
            for fl in r["fields"]:
                if fl["tag"] == "500":
                    for _, v in fl.get("subfields") or []:
                        if m := COPYIST.match(v):
                            out.setdefault(r["folder_name"], (m[1] or m[2]).strip(" ."))
    return out


def same_name(s):
    """Key for one copyist; None for names too short to tell people apart."""
    k = skeleton(s)
    return k[:22] if len(k) >= 12 else None


def fit(X, groups, lam):
    W, n = np.zeros((X.shape[1],) * 2), 0
    for g in groups:
        a = X[g] - X[g].mean(0)
        W += a.T @ a
        n += len(g) - 1
    ev, U = np.linalg.eigh(W / max(1, n))
    return U / np.sqrt(np.maximum(ev, 0) + lam)


def main():
    from .catalog import records
    from .harvest import key_of
    cat = {key_of(r, i): r for r in records() for i in range(len(r["files"]))}
    names = copyists()
    d = np.load(ROOT / "data/page_features.npz")
    keep = [i for i, k in enumerate(d["keys"].tolist()) if k in cat]
    keys, X = d["keys"][keep], d["X"][keep].astype(np.float64)
    X = (X - X.mean(0)) / (X.std(0) + 1e-6)
    vol = np.array([re.split(r"[._]", cat[k]["call"])[0] for k in keys])
    who = np.array([same_name(names.get(cat[k]["id"], "")) or "" for k in keys])
    unit = lambda a: a / (np.linalg.norm(a, axis=1, keepdims=True) + 1e-9)
    ask = [i for i in range(len(keys)) if who[i] and ((who == who[i]) & (vol != vol[i])).any()]
    fold = {w: n % 5 for n, w in enumerate(sorted({who[i] for i in ask}))}
    groups = lambda bad: [np.flatnonzero(who == w) for w in set(who) - {""} if w not in bad and (who == w).sum() > 1] + [
        g for v in np.unique(vol) if len(g := np.flatnonzero(vol == v)) > 1 and not (set(who[g]) & bad)]

    def ranks(P, qs):
        Z = unit(X @ P) if P is not None else unit(X)
        out = []
        for i in qs:
            s = Z @ Z[i]
            s[vol == vol[i]] = -9                                    # the same volume does not count
            o = np.argsort(-s)[:10]
            out.append((who[o[0]] == who[i], (who[o] == who[i]).any()))
        return out

    say = lambda r: dict(first=round(float(np.mean([a for a, _ in r])), 3), top10=round(float(np.mean([b for _, b in r])), 3))
    rep = dict(pages=len(ask), copyists=len(fold), plain=say(ranks(None, ask)),
               chance_top10=round(float(np.mean([1 - (1 - ((who == who[i]) & (vol != vol[i])).sum() / len(keys)) ** 10 for i in ask])), 4))
    res = {lam: [] for lam in (.1, 1.)}
    for f in range(5):
        bad = {w for w, n in fold.items() if n == f}
        G = groups(bad)
        for lam in res:
            res[lam] += ranks(fit(X, G, lam), [i for i in ask if who[i] in bad])
    rep["learned"] = {str(l): say(r) for l, r in res.items()}
    top = max(res, key=lambda l: rep["learned"][str(l)]["top10"])
    P = fit(X, groups(set()), top) if rep["learned"][str(top)]["top10"] > rep["plain"]["top10"] else np.eye(X.shape[1])
    np.savez(ROOT / "data/kin.npz", keys=keys, X=unit(X @ P).astype(np.float32))
    (ROOT / "runs/kin.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()

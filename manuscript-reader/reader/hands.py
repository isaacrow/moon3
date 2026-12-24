"""Which script is a page written in? Learned from the catalogue.  python -m reader.hands"""
from . import ROOT

import json


import numpy as np
import torch

FILE = ROOT / "models/mine/hands.pt"
NAMES = ["naskh", "nastaliq", "ruqah"]
_c = {}


@torch.inference_mode()
def features(rec, ims, n=14):
    """Average of what the reader's own layers see in the page's longest lines."""
    ims = sorted(ims, key=lambda i: -i.width)[:n]
    if not ims:
        return None
    f, lens = rec.hidden(*rec.batch([rec.tensor(i) for i in ims]))
    per = [torch.cat([v[:, :int(n)].mean(1), v[:, :int(n)].std(1, unbiased=False)]) for v, n in zip(f.float(), lens)]
    return torch.stack(per).mean(0).float().cpu()


def guess(rec, ims):
    from .index import stamp
    v = FILE.stat().st_mtime
    if _c.get("v") != v:
        _c.update(v=v, ck=torch.load(FILE, weights_only=True))
    ck = _c["ck"]
    if ck["reader"] != stamp(rec) or not ims:
        return None
    p = torch.softmax(((features(rec, ims) - ck["mu"]) / ck["sd"]) @ ck["w"] + ck["b"], 0)
    return dict(script=NAMES[int(p.argmax())], sure=float(p.max()))


def main():
    from .catalog import records
    from .core import open_reader
    from .harvest import PAGES, page_crops
    from .index import stamp
    rec, X, Y, P, keys, F = open_reader(), [], [], [], [], []
    for f in sorted(PAGES.glob("*.json")):                              # every page, for the app and for similar hands
        v = features(rec, page_crops(f.stem)[2])
        if v is not None:
            keys.append(f.stem), F.append(v)
    F = torch.stack(F)
    np.savez(ROOT / "data/page_features.npz", keys=np.array(keys), X=F.numpy().astype(np.float32))
    at = {k: i for i, k in enumerate(keys)}
    todo = [r for r in records() if r["script"] in NAMES and r["files"] and (PAGES / f"{r['id']}.json").exists()]
    for r in todo:
        if r["id"] in at:
            X.append(F[at[r["id"]]]), Y.append(NAMES.index(r["script"])), P.append(r["split"])
    X, Y, P = torch.stack(X), torch.tensor(Y), np.array(P)
    tr, va, te = (torch.from_numpy(P == s) for s in ("train", "val", "test"))
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
    Z = (X - mu) / sd
    cnt = torch.bincount(Y[tr], minlength=3).float()
    best = None
    bal = lambda p, y: float(np.mean([(p[y == c] == c).float().mean() for c in range(3) if (y == c).any()]))
    for wd in (1e-3, 1e-2, 1e-1, 1):
        lin = torch.nn.Linear(Z.shape[1], 3)
        o = torch.optim.LBFGS(lin.parameters(), max_iter=200, line_search_fn="strong_wolfe")
        def step():
            o.zero_grad()
            l = torch.nn.functional.cross_entropy(lin(Z[tr]), Y[tr], weight=(cnt.sum() / (3 * cnt)).sqrt()) + wd * lin.weight.square().sum() / 100
            l.backward()
            return l
        o.step(step)
        s = bal(lin(Z[va]).argmax(1), Y[va])
        if best is None or s > best[0]:
            best = (s, wd, lin.weight.detach().T.clone(), lin.bias.detach().clone())
    p = (Z[te] @ best[2] + best[3]).argmax(1)
    y = Y[te]
    rep = dict(pages=len(Y), test_pages=int(te.sum()), accuracy=float((p == y).float().mean()), balanced=bal(p, y),
               always_naskh=float((y == 0).float().mean()),
               confusion={NAMES[a]: {NAMES[b]: int(((y == a) & (p == b)).sum()) for b in range(3)} for a in range(3)})
    print(json.dumps(rep, indent=1))
    FILE.parent.mkdir(parents=True, exist_ok=True)
    torch.save(dict(mu=mu, sd=sd, w=best[2], b=best[3], reader=stamp(rec)), FILE)
    q = torch.softmax((F - mu) / sd @ best[2] + best[3], 1)
    (ROOT / "data/hands.json").write_text(json.dumps({k: dict(script=NAMES[int(v.argmax())], sure=round(float(v.max()), 3)) for k, v in zip(keys, q)}))
    (ROOT / "runs/hands.json").write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()

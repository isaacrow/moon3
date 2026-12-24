"""Put look-alike stamps together.  python -m reader.seals

Each stamp is reduced to an ink map, turned through small angles and quarter turns, and compared with the others.
"""
from . import ROOT
import json
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

SIDE = 40
TURNS = [(t, 1) for t in (-24, -16, -8, 0, 8, 16, 24, 90, 180, 270)] + [(t, z) for z in (.86, 1.16) for t in (-12, 0, 12)]


def ink(im, box, k, turn):
    """Unit vector of the stamp's ink pattern, paper removed."""
    from PIL import Image
    from scipy import ndimage as nd
    x0, y0, x1, y1 = (v * k for v in box)
    angle, zoom = turn
    m = .04 * max(x1 - x0, y1 - y0)
    cx, cy, s = (x0 + x1) / 2, (y0 + y1) / 2, (max(x1 - x0, y1 - y0) / 2 + m) * zoom
    c = im.crop([round(v) for v in (cx - s * 1.45, cy - s * 1.45, cx + s * 1.45, cy + s * 1.45)]).convert("L").resize((174, 174), Image.BILINEAR)
    c = c.rotate(angle, Image.BILINEAR).crop((27, 27, 147, 147))
    a = np.asarray(c, np.float32)
    a = nd.percentile_filter(a[::4, ::4], 80, size=11).repeat(4, 0).repeat(4, 1) - a
    a = np.clip(a / (np.percentile(a, 96) + 6), 0, 1)
    yy, xx = np.mgrid[-1:1:120j, -1:1:120j]
    a = nd.gaussian_filter(a, 1.6).reshape(SIDE, 3, SIDE, 3).mean((1, 3))
    a = a - nd.gaussian_filter(a, 3)                                  # strokes, not blots
    r = np.hypot(xx, yy)[1::3, 1::3]
    a = a * np.clip((1.02 - r) / .22, .15, 1)                         # the pattern counts more than the rim
    return (a / (np.linalg.norm(a) + 1e-6)).ravel()


def _job(j):
    from .core import open_page
    from .objects import _calm
    _calm()
    path, width, boxes = j
    im = open_page(path)
    return [[ink(im, b, im.width / width, t) for t in TURNS] for b in boxes]


def main(cut=.52):
    from .catalog import records
    from .harvest import PAGES, key_of
    from .library import stamps
    cat = {key_of(r, i): dict(file=f) for r in records() for i, f in enumerate(r["files"])}
    S, t, by = stamps(cat, 10 ** 6), time.time(), {}
    for s in S:
        by.setdefault(s["key"], []).append(s)
    jobs = [(cat[k]["file"], json.loads((PAGES / f"{k}.json").read_text(encoding="utf-8"))["size"][0], [s["box"] for s in v]) for k, v in by.items()]
    ids, V = [s["key"] + json.dumps(s["box"]) for v in by.values() for s in v], []
    with ProcessPoolExecutor(5) as ex:
        for r in ex.map(_job, jobs, chunksize=4):
            V += r
    V = np.array(V, np.float32)                                      # stamps, turns, pixels
    n, base = len(V), V[:, TURNS.index((0, 1))].reshape(-1, SIDE, SIDE)
    sim = np.zeros((n, n), np.float32)
    shifts = [(y, x) for y in (-3, -1, 1, 3) for x in (-3, -1, 1, 3)] + [(0, 0)]
    for a in range(len(TURNS)):
        for y, x in shifts:
            sim = np.maximum(sim, V[:, a] @ np.roll(base, (y, x), (1, 2)).reshape(n, -1).T)
    sim = np.maximum(sim, sim.T)
    np.savez_compressed(ROOT / "data/stamp_sim.npz", ids=np.array(ids), sim=sim)
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    d = np.clip(1 - sim, 0, 2)
    np.fill_diagonal(d, 0)
    lab = fcluster(linkage(squareform(d, checks=False), "average"), 1 - cut, "distance")
    size = np.bincount(lab)
    (ROOT / "data/stamp_groups.json").write_text(json.dumps({i: int(l) for i, l in zip(ids, lab) if size[l] > 1}))
    print(n, "stamps", int((size > 1).sum()), "groups", "largest", np.sort(size)[::-1][:12].tolist(), f"{time.time() - t:.0f}s")


if __name__ == "__main__":
    main()

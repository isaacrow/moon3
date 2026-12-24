"""Things on the page that are not lines of text: library stamps (any ink) and red (rubric) ink.

Red ink is found by colour. Stamps: every compact patch of marks is a candidate, and a small
classifier trained on hand-labelled examples (data/objects) decides.
"""
from . import ROOT
import numpy as np
from scipy import ndimage as nd

MODEL = ROOT / "models/mine/stamps.npz"
SIDE = 1100
_m = {}


def _prepare(im):
    from skimage.color import rgb2lab
    k = min(1, SIDE / max(im.size))
    s = im.convert("RGB").resize((max(1, round(im.width * k)), max(1, round(im.height * k))))
    L = rgb2lab(np.asarray(s, np.float32) / 255)
    q = nd.percentile_filter(L[::8, ::8, 0], 70, size=9)
    ab = [nd.median_filter(L[::8, ::8, c], size=9) for c in (1, 2)]
    z = (L.shape[0] / q.shape[0], L.shape[1] / q.shape[1])
    paper = np.stack([nd.zoom(c, z, order=1) for c in (q, *ab)], -1)
    return s, k, L, L - paper, paper[..., 0] > 45


def red(im):
    _, k, L, d, page = _prepare(im)
    m = page & (d[..., 0] < -5) & (d[..., 1] > 14) & (d[..., 2] > -8)
    short = min(L.shape[:2])
    lab, _ = nd.label(nd.binary_dilation(m, iterations=max(1, int(short * .004))))
    out = []
    for i, b in enumerate(nd.find_objects(lab), 1):
        h, w = b[0].stop - b[0].start, b[1].stop - b[1].start
        px = int((m[b] & (lab[b] == i)).sum())
        if max(h, w) >= short * .024 and px >= 40 and max(h, w) < 8 * short * .1:
            out.append(dict(kind="red ink", box=[round(v / k) for v in (b[1].start, b[0].start, b[1].stop, b[0].stop)]))
    return out


def candidates(im):
    """Compact, roughly square patches of marks, at a few joining distances. -> (small image, scale, boxes)"""
    s, k, L, d, page = _prepare(im)
    ink = page & (d[..., 0] < -9)
    inkb = np.median(L[..., 2][ink]) if ink.any() else 0
    blue = page & (d[..., 0] < -4) & (L[..., 2] < min(inkb - 5, 2)) & (d[..., 2] < -7)
    short, boxes = min(L.shape[:2]), []
    for m, reach in ((blue, 3), (blue, 7), (ink, 1), (ink, 3), (ink, 5)):
        lab, _ = nd.label(nd.binary_dilation(m, iterations=reach))
        for i, b in enumerate(nd.find_objects(lab), 1):
            y0, y1, x0, x1 = b[0].start, b[0].stop, b[1].start, b[1].stop
            h, w = y1 - y0, x1 - x0
            if .055 * short < min(h, w) and max(h, w) < .36 * short and .45 < w / h < 2.2:
                if (m[b] & (lab[b] == i)).sum() > .05 * h * w:
                    boxes.append((x0, y0, x1, y1))
    keep = []
    for b in sorted(boxes, key=lambda b: (b[0] - b[2]) * (b[3] - b[1])):
        if all(_iou(b, o) < .6 for o in keep):
            keep.append(b)
    return s, k, keep


def _iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0
    return w * h / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h)


def describe(s, b):
    """Shape (gradient directions) and colour of a patch."""
    from skimage.color import rgb2lab
    from skimage.feature import hog
    p = 4
    c = s.crop((b[0] - p, b[1] - p, b[2] + p, b[3] + p)).resize((64, 64))
    a = np.asarray(c, np.float32) / 255
    g = a.mean(2)
    lo, hi = np.percentile(g, (3, 90))
    n = np.clip((g - lo) / max(.05, hi - lo), 0, 1)
    lab = rgb2lab(a)
    dark = n < .5
    bright = ~dark
    col = [(lab[..., c][dark].mean() if dark.any() else 0) - (lab[..., c][bright].mean() if bright.any() else 0) for c in range(3)]
    r = np.hypot(*np.mgrid[-1:1:64j, -1:1:64j])
    rings = [1 - n[(r >= i / 7 * 1.05) & (r < (i + 1) / 7 * 1.05)].mean() for i in range(7)]
    return np.concatenate([hog(n, 8, (16, 16), (2, 2)), hog(nd.gaussian_filter(n, 2), 8, (32, 32), (1, 1)), np.array(col) / 20,
                           np.array(rings) * 2, [(b[2] - b[0]) / (b[3] - b[1]), dark.mean() * 2, max(b[2] - b[0], b[3] - b[1]) / min(s.size) * 5]])


def colours(c):
    """How colourful and how varied: painted ornament against ink on paper."""
    from skimage.color import rgb2lab
    lab = rgb2lab(np.asarray(c.resize((48, 48)), np.float32) / 255)
    a, b = lab[..., 1] - np.median(lab[..., 1]), lab[..., 2] - np.median(lab[..., 2])
    return np.array([a.std() / 5, b.std() / 5, (b < -14).mean() * 4, (b > 14).mean() * 4, (a > 10).mean() * 4, (a < -8).mean() * 4,
                     np.hypot(a, b).mean() / 5, lab[..., 0].std() / 10])


def score(X):
    """-> (n, 2): chance of stamp, chance of decoration"""
    v = MODEL.stat().st_mtime
    if _m.get("v") != v:
        _m.update(v=v, ck=dict(np.load(MODEL)))
    c = _m["ck"]
    z = ((X - c["mu"]) / c["sd"]) @ c["w"].T + c["b"]
    e = np.exp(z - z.max(1, keepdims=True))
    return (e / e.sum(1, keepdims=True))[:, 1:]


def patches(im):
    """Stamps and painted decoration."""
    if not MODEL.exists():
        return []
    s, k, bs = candidates(im)
    if not bs:
        return []
    X = np.stack([np.concatenate([describe(s, b), colours(s.crop((b[0] - 6, b[1] - 6, b[2] + 6, b[3] + 6)))]) for b in bs])
    p, out = score(X), []
    for j, (kind, cut) in enumerate((("stamp", "cut_stamp"), ("decoration", "cut_deco"))):
        mine = []
        for i in np.argsort(-p[:, j]):
            if p[i, j] >= float(_m["ck"][cut]) and all(_iou(bs[i], o) < .1 and not _inside(bs[i], o) for o in mine):
                mine.append(bs[i])
                out.append(dict(kind=kind, sure=round(float(p[i, j]), 2), box=[round(v / k) for v in bs[i]]))
    return out


def _inside(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w > 0 and h > 0 and w * h > .6 * min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


def find(im):
    return patches(im) + red(im)


# ---------------------------------------------------------------- the whole collection
DB = ROOT / "data/objects.db"
VERSION = 1


def connect():
    import sqlite3
    c = sqlite3.connect(DB, timeout=30)
    c.executescript("""create table if not exists page(page text primary key, v text, found text) without rowid;
                       create table if not exists verdict(page text, box text, kind text, primary key(page, box)) without rowid;
                       pragma journal_mode=wal;""")
    return c


def version():
    return f"{VERSION}-{int(MODEL.stat().st_mtime) if MODEL.exists() else 0}"


def on_page(path, d):
    """Objects in the coordinates of the page's line file d; red ink counts only where it lies on writing."""
    from .core import open_page
    im = open_page(path)
    k = d["size"][0] / im.width
    boxes = [(min(p[0] for p in l["poly"]), min(p[1] for p in l["poly"]), max(p[0] for p in l["poly"]), max(p[1] for p in l["poly"]))
             for l in d["lines"]]
    out = []
    for o in find(im):
        o["box"] = [round(x * k) for x in o["box"]]
        if o["kind"] == "red ink":                                  # red covers and stains are not rubrics
            x, y = (o["box"][0] + o["box"][2]) / 2, (o["box"][1] + o["box"][3]) / 2
            hit = [n for n, b in enumerate(boxes) if b[0] <= x <= b[2] and b[1] <= y <= b[3]]
            if not hit:
                continue
            o["line"] = hit[0]
        out.append(o)
    return out


def get(key, path, d):
    """Stored result for a page, worked out on first use; answers given in the app win."""
    import json
    c = connect()
    r = c.execute("select found from page where page=? and v=?", (key, version())).fetchone()
    if r:
        found = json.loads(r[0])
    else:
        found = on_page(path, d)
        c.execute("insert or replace into page values(?,?,?)", (key, version(), json.dumps(found)))
        c.commit()
    say = {b: k for b, k in c.execute("select box,kind from verdict where page=?", (key,))}
    for o in found:
        o["kind"] = say.get(json.dumps(o["box"]), o["kind"])
    c.close()
    return [o for o in found if o["kind"] != "none"]


def _job(a):
    import json
    key, path, f = a
    try:
        return key, on_page(path, json.loads(open(f, encoding="utf-8").read())), None
    except Exception as e:
        return key, None, f"{type(e).__name__}: {e}"


def _calm():
    """Leave the processor to whoever needs it more."""
    import ctypes
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)


def scan(workers):
    import json
    import time
    from concurrent.futures import ProcessPoolExecutor
    from .catalog import records
    from .harvest import PAGES, key_of
    c, t = connect(), time.time()
    done = {p for p, in c.execute("select page from page where v=?", (version(),))}
    todo = [(key_of(r, i), f, str(PAGES / f"{key_of(r, i)}.json")) for r in records() for i, f in enumerate(r["files"])]
    todo = [j for j in todo if j[0] not in done and (PAGES / f"{j[0]}.json").exists()]
    print(len(todo), "pages to look at", flush=True)
    bad = 0
    with ProcessPoolExecutor(workers, initializer=_calm) as ex:
        for n, (k, o, e) in enumerate(ex.map(_job, todo, chunksize=4), 1):
            if e:
                bad += 1
                print(k, e[:120], flush=True)
            else:
                c.execute("insert or replace into page values(?,?,?)", (k, version(), json.dumps(o)))
            if n % 200 == 0:
                c.commit()
                print(f"{n}/{len(todo)} {time.time() - t:.0f}s", flush=True)
    c.commit()
    print("done", len(todo), "failed", bad, f"{time.time() - t:.0f}s")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["scan"])
    ap.add_argument("--workers", type=int, default=5)
    scan(ap.parse_args().workers)

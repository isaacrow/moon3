"""The map of a page: the ink itself, traced. Every stroke is given to its letter, word and line; what no line claims is shown too.

Where one letter ends and the next begins inside a joined word is worked out from the reading, so those cuts are close, not exact.
"""
import json

import numpy as np
from scipy import ndimage as nd

from . import ROOT

HOME, VERSION, MOST = ROOT / "cache/map", 2, 2400
DOTTED = set("بتثجخذزشضظغفقنيةپچژئ")


def ink(im):
    """-> (what is ink, its colour against the paper): dark against its own surroundings, on the page and not beside it"""
    from skimage.color import rgb2lab
    from skimage.filters import threshold_sauvola
    a = np.asarray(im.convert("RGB"), np.float32) / 255
    L = rgb2lab(a).astype(np.float32)
    g = nd.gaussian_filter(L[..., 0], .7)
    q = L[::8, ::8]
    back = np.stack([nd.zoom(f(q[..., c]), (g.shape[0] / q.shape[0], g.shape[1] / q.shape[1]), order=1) for c, f in
                     ((0, lambda x: nd.percentile_filter(x, 75, size=9)), (1, lambda x: nd.median_filter(x, size=9)), (2, lambda x: nd.median_filter(x, size=9)))], -1)
    d = L - back
    w = max(25, int(min(g.shape) / 28) | 1)
    m = (g < threshold_sauvola(g, w, k=.12, r=50)) & (d[..., 0] < -9) & (back[..., 0] > 42)
    m |= (d[..., 1] > 17) & (d[..., 0] < -5) & (back[..., 0] > 42)      # red ink is not always dark
    # the table under the book is not the book: the bright ground that hangs together, holes filled
    from skimage.filters import threshold_otsu
    b = nd.gaussian_filter(q[..., 0], 4)
    t = threshold_otsu(b)
    hi, lo = b > t, b <= t
    if lo.any() and hi.any() and b[hi].mean() - b[lo].mean() > 18 and b[lo].mean() < 60:
        lab, n = nd.label(hi)
        a = np.bincount(lab.ravel(), minlength=n + 1)
        a[0] = 0
        page = nd.binary_erosion(nd.binary_fill_holes(np.isin(lab, np.nonzero(a > .25 * a.max())[0])), iterations=1, border_value=1)
        m &= nd.zoom(page.astype(np.float32), (g.shape[0] / b.shape[0], g.shape[1] / b.shape[1]), order=1) > .5
    return m, d


def outline(m, x0, y0, k, keep=6):
    """The edge of a shape as an SVG path, holes included"""
    from skimage.measure import approximate_polygon, find_contours
    out = []
    for c in find_contours(np.pad(m, 1).astype(np.float32), .5):
        if len(c) < keep:
            continue
        c = approximate_polygon(c, .55)
        if len(c) > 3:
            out.append("M" + "L".join(f"{(x - 1 + x0 + .5) * k:.0f} {(y - 1 + y0 + .5) * k:.0f}" for y, x in c[:-1]) + "Z")
    return "".join(out)


def along(base, x, y):
    """How far along the writing line every point lies, 0 to 1"""
    b = np.asarray(base, float)
    s = np.hypot(*np.diff(b, axis=0).T)
    at, best, f = np.r_[0, np.cumsum(s)], np.full(len(x), np.inf), np.zeros(len(x))
    for i in range(len(s)):
        if not s[i]:
            continue
        u = (b[i + 1] - b[i]) / s[i]
        t = (x - b[i, 0]) * u[0] + (y - b[i, 1]) * u[1]
        lo, hi = -np.inf if i == 0 else 0, np.inf if i == len(s) - 1 else s[i]
        c = np.clip(t, lo, hi)
        d = np.hypot(b[i, 0] + c * u[0] - x, b[i, 1] + c * u[1] - y)
        n = d < best
        best[n], f[n] = d[n], (at[i] + c[n]) / at[-1]
    return f


def trace(im, size, lines, objects=()):
    """lines: [{n, base, poly, letters: [[letter, from, to, sure, word], ...]}] -> letters, shapes, numbers. All in the page's own measure."""
    from skimage.draw import polygon
    k = max(1, max(size) / MOST)                                     # one point here is k points of the page
    im = im.resize((round(size[0] / k), round(size[1] / k)))
    m, d = ink(im)
    H, W = m.shape
    rd = m & (nd.gaussian_filter(d[..., 1], 1) > 13)                 # red and black ink are apart even where they touch
    lab, n = nd.label(m & ~rd, np.ones((3, 3)))
    more, n2 = nd.label(rd, np.ones((3, 3)))
    lab[rd] = more[rd] + n
    n += n2
    area = np.bincount(lab.ravel(), minlength=n + 1)
    dist = nd.distance_transform_edt(m)
    mid = dist[(dist > .9) & (dist == nd.maximum_filter(dist, 3))]
    pen = float(np.median(mid)) * 2 if len(mid) else 4.
    area[0] = 0
    m &= area[lab] >= max(5, pen * pen * .22)
    lab[~m] = 0
    own = np.zeros((H, W), np.int32)                                 # which line's ground
    for i, l in enumerate(lines, 1):
        p = np.asarray(l["poly"], float) / k
        y, x = polygon(p[:, 1], p[:, 0], (H, W))
        own[y, x] = i
    box = nd.find_objects(lab, n)
    ys, xs = np.nonzero(m)
    c, o = lab[ys, xs], own[ys, xs]
    N = len(lines) + 1
    cnt = np.bincount(c * N + o, minlength=(n + 1) * N).reshape(n + 1, N)
    size_ = cnt.sum(1)
    main = cnt[:, 1:].argmax(1) + 1 if N > 1 else np.zeros(n + 1, int)
    claimed = (cnt[:, 1:].max(1) if N > 1 else np.zeros(n + 1)) > .3 * np.maximum(size_, 1)
    big = np.array([0] + [0 if b is None else max(b[0].stop - b[0].start, b[1].stop - b[1].start) for b in box])
    boxed = np.zeros(n + 1, bool)
    shapes = []
    for ob in objects:
        x0, y0, x1, y1 = [int(v / k) for v in ob["box"]]
        if ob["kind"] == "red ink":
            continue
        sub = lab[y0:y1, x0:x1]
        ids = np.unique(sub[sub > 0])
        ids = [i for i in ids if (lambda b: min(b[1].stop, x1) - max(b[1].start, x0) > .6 * (b[1].stop - b[1].start) and min(b[0].stop, y1) - max(b[0].start, y0) > .6 * (b[0].stop - b[0].start))(box[i - 1])]
        boxed[ids] = True
        shapes.append(dict(kind=ob["kind"], sure=ob.get("sure"), box=ob["box"], d=outline(np.isin(sub, ids), x0, y0, k)))
    wide = big > .3 * min(H, W)                                      # ruling, edges and folds are longer than any word
    high = np.array([0] + [0 if b is None else b[0].stop - b[0].start for b in box])
    bar = (big > 16 * pen) & (size_ < 2.6 * pen * big) & (high < .2 * big)       # a line drawn over or under words is not a letter
    red = np.zeros(n + 1)
    np.add.at(red, c, d[ys, xs, 1])
    red = red / np.maximum(size_, 1) > 12
    for q in np.nonzero(bar & ~red & claimed)[0]:                    # a long stretched letter has nothing above or below it, an added line has
        b, i = box[q - 1], main[q]
        y0, y1 = np.nonzero((own[:, b[1]] == i).any(1))[0][[0, -1]]
        other = (lab[y0:y1 + 1, b[1]] > 0) & (lab[y0:y1 + 1, b[1]] != q) & (own[y0:y1 + 1, b[1]] == i)
        bar[q] = other.any(0).mean() > .6
    line_of = np.where(o > 0, o, np.where(claimed[c], main[c], 0))
    line_of[boxed[c] | bar[c] | wide[c] & ~claimed[c]] = 0
    # ---- strokes to letters
    letters = []
    order = np.argsort(line_of, kind="stable")
    cut = np.searchsorted(line_of[order], np.arange(N + 1))
    for i, l in enumerate(lines, 1):
        T, sel = [t for t in l["letters"] if t[0] != " "], order[cut[i]:cut[i + 1]]
        if not T or not len(sel):
            continue
        X, Y, C = xs[sel], ys[sel], c[sel]
        f = along(np.asarray(l["base"], float) / k, X + .5, Y + .5)
        at = np.array([(t[1] + t[2]) / 2 for t in T])
        by = np.argsort(at)
        s = at[by]
        who = by[np.searchsorted((s[1:] + s[:-1]) / 2, f)]
        step = abs(np.median(np.diff(s))) if len(s) > 1 else 1
        dot = np.array([t[0] in DOTTED for t in T])
        for q in np.unique(C):
            g = np.nonzero(C == q)[0]
            v = np.bincount(who[g], minlength=len(T))
            if len(g) < 4.5 * pen * pen and big[q] < 4 * pen:        # a dot goes whole, and to a letter that has dots
                a = f[g].mean()
                near = np.abs(at - a) + np.where(dot, 0, step * 1.1)
                who[g] = near.argmin()
            elif v.max() > .8 * len(g):
                who[g] = v.argmax()
        for j in np.unique(who):
            g = who == j
            x, y = X[g], Y[g]
            x0, y0, x1, y1 = x.min(), y.min(), x.max() + 1, y.max() + 1
            z = np.zeros((y1 - y0, x1 - x0), bool)
            z[y - y0, x - x0] = True
            p = outline(z, x0, y0, k)
            if p:
                letters.append(dict(n=l["n"], w=T[j][4], k=int(j), c=T[j][0], p=T[j][3], box=[round(float(v) * k) for v in (x0, y0, x1, y1)], d=p,
                                    **({"red": True} if red[C[g]].mean() > .5 else {})))
    # ---- what no line claims
    left = [q for q in range(1, n + 1) if size_[q] and (not claimed[q] or bar[q]) and not boxed[q] and size_[q] > 6 * pen * pen]
    for q in sorted(left, key=lambda q: -size_[q])[:260]:
        b = box[q - 1]
        h, w = b[0].stop - b[0].start, b[1].stop - b[1].start
        e = 3 if max(h, w) < .05 * min(H, W) else .018 * min(H, W)
        edge = b[0].start < e or b[1].start < e or b[0].stop > H - e or b[1].stop > W - e
        thin = size_[q] / max(h, w) < 5 * pen
        kind = "ruling" if bar[q] or max(h, w) > .16 * min(H, W) and thin and min(h, w) < .12 * max(h, w) else "edge" if edge or size_[q] > .012 * H * W else "drawing" if min(h, w) > 11 * pen else "unread"
        if kind != "edge":
            shapes.append(dict(kind=kind, box=[round(v * k) for v in (b[1].start, b[0].start, b[1].stop, b[0].stop)], d=outline(lab[b] == q, b[1].start, b[0].start, k), **({"red": True} if red[q] else {})))
    return dict(size=list(size), letters=letters, shapes=shapes, pen=round(pen * k, 1), strokes=int((size_ > 0).sum()))


def get(key, path, size, lines, objects, stamp):
    """Kept until the reading of the page changes"""
    import hashlib
    from .core import open_page
    v = hashlib.sha1(f"{VERSION}|{stamp}|{json.dumps([[l['n'], l['letters'], l['poly'][:3]] for l in lines])}|{json.dumps(objects)}".encode()).hexdigest()[:16]
    f = HOME / f"{key}.json"
    try:
        r = json.loads(f.read_text("utf-8"))
        if r["v"] == v:
            return r
    except (OSError, ValueError, KeyError):
        pass
    r = dict(trace(open_page(path), size, lines, objects), v=v)
    HOME.mkdir(parents=True, exist_ok=True)
    t = f.with_suffix(".tmp")
    t.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), "utf-8")
    t.replace(f)
    return r

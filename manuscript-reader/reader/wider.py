"""Lines whose first or last letters were cut off are made longer, as far as the ink of the same line goes.

The line finder often stops a little early on large or faint writing. Every end is looked at: the strip beside it, as
high as the line, up to the next line or the edge of the paper. Where ink goes on, the line goes on. The number and the
order of the lines stay, because corrections are kept by line number.
"""
import numpy as np

REACH, STEP = 2.2, 12                                                # how far to look, in heights of the line; points along a line


def shape(l):
    """-> (x, top, bottom, middle) along the line, or None"""
    P, B = np.array(l["poly"], float), np.array(l["base"], float)
    if len(P) < 4 or len(B) < 2:
        return None
    x0, x1 = P[:, 0].min(), P[:, 0].max()
    if x1 - x0 < 12 or abs(B[-1][0] - B[0][0]) < 1.5 * abs(B[-1][1] - B[0][1]):      # upright or aslant: left as it is
        return None
    X, Q = np.linspace(x0 + 1, x1 - 1, STEP), np.vstack([P, P[:1]])
    top, low = np.full(STEP, np.nan), np.full(STEP, np.nan)
    for i, x in enumerate(X):
        a, b = Q[:-1], Q[1:]
        k = (a[:, 0] <= x) != (b[:, 0] <= x)
        y = a[k, 1] + (x - a[k, 0]) / (b[k, 0] - a[k, 0]) * (b[k, 1] - a[k, 1])
        if len(y):
            top[i], low[i] = y.min(), y.max()
    if np.isnan(top).any():
        return None
    return X, top, low


def ends(gray, l, others):
    """-> (how far the ink goes on to the left, to the right), in pixels"""
    s = shape(l)
    if s is None:
        return 0, 0
    X, top, low = s
    h = float(np.median(low - top))
    if h < 8:
        return 0, 0
    H, W = gray.shape
    got = []
    for side in (-1, 1):
        e = 0 if side < 0 else -1
        k = slice(0, 4) if side < 0 else slice(-4, None)
        y0, y1, x = float(np.median(top[k])), float(np.median(low[k])), X[e]
        slope = float(np.clip(np.polyfit(X, (top + low) / 2, 1)[0], -.2, .2))
        room = min(REACH * h, x - 2 if side < 0 else W - 3 - x)
        for o in others:                                             # the next line on the same row ends the search
            if o is l:
                continue
            ox0, oy0, ox1, oy1 = o["box"]
            if min(y1, oy1) - max(y0, oy0) > .3 * min(y1 - y0, oy1 - oy0):
                if side > 0 and ox1 > x + 2:
                    room = min(room, max(0, ox0 - x - 2))
                if side < 0 and ox0 < x - 2:
                    room = min(room, max(0, x - ox1 - 2))
        n = int(room)
        if n < 4:
            got.append(0)
            continue
        m = (y1 - y0) * .12                                          # the core of the strip: not the letters of the lines above and below
        cols = np.arange(1, n + 1)
        xs = np.clip((x + side * cols).astype(int), 0, W - 1)
        ys = (y0 + m)[None] if np.ndim(y0) else np.array([y0 + m])
        hh = max(4, int(y1 - y0 - 2 * m))
        rows = np.clip((ys[0] + np.arange(hh)[:, None] + slope * side * cols[None]).astype(int), 0, H - 1)
        strip = gray[rows, np.broadcast_to(xs, rows.shape)].astype(float)
        a, b = max(0, int(X[0])), min(W, int(X[-1]))
        inside = gray[max(0, int(np.median(top))):int(np.median(low)) + 1, a:b]
        if inside.size < 50:
            got.append(0)
            continue
        dark, light = np.percentile(inside, 6), np.percentile(inside, 70)
        if light - dark < 18:
            got.append(0)
            continue
        ink = (strip < dark + .45 * (light - dark)).mean(0)
        back = np.median(strip)                                      # the dark beyond the edge of the paper is not ink
        there = (ink > .06) & (ink < .75)
        if back < dark + .55 * (light - dark):
            got.append(0)
            continue
        last, gap = 0, 0
        for i, t in enumerate(there):
            gap = 0 if t else gap + 1
            if t:
                last = i + 1
            if gap > .55 * h:
                break
        got.append(min(n, int(last + .12 * h)) if last > .08 * h else 0)
    return tuple(got)


def longer(l, left, right):
    """The line with its outline and its base line drawn on by so many pixels"""
    s = shape(l)
    if s is None or not (left or right):
        return l
    X, top, low = s
    top[:2], low[:2], top[-2:], low[-2:] = np.median(top[:4]), np.median(low[:4]), np.median(top[-4:]), np.median(low[-4:])      # outlines run to a point at their ends
    P, B = [list(map(float, p)) for p in l["poly"]], sorted(([float(v) for v in p] for p in l["base"]), key=lambda p: p[0])
    slope = float(np.clip(np.polyfit(X, (top + low) / 2, 1)[0], -.2, .2))
    turned = l["base"][0][0] > l["base"][-1][0]
    up, down = list(map(list, zip(X, top))), list(map(list, zip(X, low)))
    if left:
        t, b = float(np.median(top[:4])), float(np.median(low[:4]))
        up.insert(0, [X[0] - left, t - slope * left]), down.insert(0, [X[0] - left, b - slope * left])
        B.insert(0, [X[0] - left, B[0][1] - slope * (B[0][0] - X[0] + left)])
    if right:
        t, b = float(np.median(top[-4:])), float(np.median(low[-4:]))
        up.append([X[-1] + right, t + slope * right]), down.append([X[-1] + right, b + slope * right])
        B.append([X[-1] + right, B[-1][1] + slope * (X[-1] + right - B[-1][0])])
    del P
    out = lambda L: [[int(round(x)), int(round(y))] for x, y in L]
    return dict(l, poly=out(up + down[::-1]), base=out(B[::-1] if turned else B))


def page(im, lines):
    """-> {number: the longer line} for the lines of a page that were cut short"""
    gray, L = np.asarray(im.convert("L")), []
    for l in lines:
        P = np.array(l["poly"] or [[0, 0]])
        L.append(dict(l, box=(P[:, 0].min(), P[:, 1].min(), P[:, 0].max(), P[:, 1].max())))
    out = {}
    for n, l in enumerate(L):
        if l.get("hidden") or l.get("added") or l.get("flipped"):
            continue
        a, b = ends(gray, l, L)
        if a or b:
            new = longer(lines[n], a, b)
            H, W = gray.shape
            for k in ("poly", "base"):
                new[k] = [[min(W - 1, max(0, x)), min(H - 1, max(0, y))] for x, y in new[k]]
            out[n] = new
    return out


def cut(im, l):
    """The picture of one line, straightened, as kraken cuts it"""
    from kraken.containers import BaselineLine, Segmentation
    from kraken.lib.segmentation import extract_polygons
    ln = BaselineLine(id="0", baseline=l["base"], boundary=l["poly"])
    seg = Segmentation(type="baselines", imagename="", text_direction="horizontal-rl", script_detection=False, lines=[ln], regions={}, line_orders=[])
    return next(extract_polygons(im, seg))[0]


def better(old, new):
    """old, new: (text, how sure, letters) of a line as it was and made longer. True if the old part reads the same and the added letters are clear"""
    from .text import distance, skeleton
    a, b = skeleton(old[0]), skeleton(new[0])
    if len(b) <= len(a):
        return False
    if not a:
        return new[1] > .8 and len(b) > 2
    best = min(range(len(b) - len(a) + 1), key=lambda i: distance(a, b[i:i + len(a)]))
    same = distance(a, b[best:best + len(a)]) <= .15 * len(a) + 1
    ch = [c for c in new[2][::-1] if skeleton(c[0])]                 # in reading order, like the bare letters
    extra = [c[3] for c in ch[:best] + ch[best + len(a):]]
    return same and bool(extra) and sum(extra) / len(extra) > .78


def apply(key, rec=None):
    """Makes the short lines of a page longer where the large reader sees that it helps. -> how many lines
    Each longer line remembers its earlier outline ("short"), and a page is looked at once ("wider")."""
    import io
    import json
    from PIL import Image
    from . import two
    from .core import open_page
    from . import here
    from .harvest import PAGES, page_crops, pictures
    from .mend import corrected
    from .pack import small
    from .teach import write_page
    pictures(key)                                                    # a page that comes without them is cut first: that moves every line's place in the file
    d = json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8"))
    if d.get("wider") or key in corrected():                         # a corrected line was typed for the picture as it is
        return 0
    im = open_page(here(d["path"]))
    if list(im.size) != list(d["size"]):
        return 0
    new, crops = {}, page_crops(key)[2]
    for n, l in page(im, d["lines"]).items():
        try:
            c = cut(im, l)
            if c.width >= 24 and c.height >= 8:
                j, w = small(c)
                new[n] = (l, j, w, c.width)
        except (ValueError, StopIteration, IndexError):
            continue
    good = []
    if new:
        rec, N = rec or two.reader("large"), list(new)
        was, now = rec.read([crops[n] for n in N], 8), rec.read([Image.open(io.BytesIO(new[n][1])).convert("L") for n in N], 8)
        good = [n for n, a, b in zip(N, was, now) if better(a, b)]
    d["wider"] = 1
    old, blob = (PAGES / f"{key}.bin").read_bytes(), b""
    for n, l in enumerate(d["lines"]):
        j = old[l["o"]:l["o"] + l["s"]]
        if n in good:
            new_, j, w, cw = new[n]
            l.update(short=[l["base"], l["poly"]], base=new_["base"], poly=new_["poly"], w=w, cw=cw)
        l.update(o=len(blob), s=len(j))
        blob += j
    write_page(key, d, blob)
    return len(good)

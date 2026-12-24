"""Which part of the page a line belongs to: the text itself, a note in the margin, a heading, or a column of verse.

Worked out from where the lines stand, so it needs no training and costs nothing. When in doubt a line is plain text.
"""
import numpy as np

KINDS = ("text", "margin", "heading", "verse")


def _box(l):
    b = np.array(l["base"], float)
    p = np.array(l["poly"], float) if len(l["poly"]) > 2 else b
    d = b[-1] - b[0]
    return b[:, 0].min(), b[:, 0].max(), b[:, 1].mean(), abs(np.degrees(np.arctan2(d[1], d[0] or 1e-9))) % 180, float(np.hypot(*d)), np.ptp(p[:, 1])


def _rows(B, level, p, b):
    """How many rows have a line in both stretches"""
    of = lambda s: [B[i][2] for i in level if B[i][0] > s[0] - .3 * (s[1] - s[0]) and B[i][1] < s[1] + .3 * (s[1] - s[0]) and B[i][1] - B[i][0] > .5 * (s[1] - s[0])]
    l, r = of(p), of(b)
    tall = np.median([B[i][5] for i in level])
    return sum(any(abs(y - z) < .5 * tall for z in r) for y in l)


def kinds(lines, size):
    """-> one word of KINDS for each line"""
    out = ["text"] * len(lines)
    if len(lines) < 4:
        return out
    B = [_box(l) for l in lines]
    tilt = [min(b[3], 180 - b[3]) for b in B]
    level = [i for i in range(len(B)) if tilt[i] < 18]
    if len(level) < .5 * len(B):                                    # the whole page is written aslant
        return out
    W, x = size[0], np.zeros(200)
    for i in level:                                                 # how many lines stand over each part of the page's width
        x[int(max(0, B[i][0]) / W * 199):int(min(W, B[i][1]) / W * 199) + 1] += 1
    # blocks of writing side by side (two pages in one photo, or two columns): stretches that many lines share
    on, blocks, a = x >= max(3, .3 * np.percentile(x[x > 0], 90)), [], None
    for k in range(201):
        v = k < 200 and on[k]
        if v and a is None:
            a = k
        elif not v and a is not None:
            blocks.append((a / 199 * W, k / 199 * W))
            a = None
    joined = []                                                     # the two halves of a page of verse are narrow, alike and close together
    for b in blocks:
        p = joined[-1] if joined else None
        w = b[1] - b[0]
        if p and max(w, p[1] - p[0]) < (.2 if W > size[1] else .42) * W and min(w, p[1] - p[0]) > .07 * W and .65 < w / (p[1] - p[0]) < 1.55 and b[0] - p[1] < .4 * w and w + p[1] - p[0] > .15 * W and _rows(B, level, p, b) >= 4:
            joined[-1] = (p[0], b[1])
        else:
            joined.append(b)
    blocks = [b for b in joined if b[1] - b[0] > .18 * W]
    if not blocks:
        return out
    home = {}
    for i in range(len(B)):
        x0, x1 = B[i][:2]
        over = [max(0, min(x1, b[1]) - max(x0, b[0])) / max(1, x1 - x0) for b in blocks]
        k = int(np.argmax(over))
        if tilt[i] >= 18 or over[k] < .35:
            out[i] = "margin"
        else:
            home[i] = k
    if sum(B[i][4] for i in range(len(B)) if out[i] == "margin") > .5 * sum(b[4] for b in B):
        return ["text"] * len(lines)                                # no clear body of text to be beside
    for k, (a, b) in enumerate(blocks):
        mine = sorted((i for i in home if home[i] == k), key=lambda i: B[i][2])
        full = [i for i in mine if B[i][1] - B[i][0] > .7 * (b - a)]
        if len(mine) < 4:
            continue
        gap = np.median(np.diff([B[i][2] for i in (full if len(full) > 3 else mine)])) if len(mine) > 1 else 0
        gap = max(gap, np.median([B[i][5] for i in mine]) * .5)
        # verse: two halves of about one width beside each other, row after row
        pairs = []
        for u, i in enumerate(mine):
            for j in mine[u + 1:]:
                if B[j][2] - B[i][2] > .4 * gap:
                    break
                wi, wj = B[i][1] - B[i][0], B[j][1] - B[j][0]
                if min(wi, wj) > .28 * (b - a) and max(wi, wj) < .56 * (b - a) and min(B[i][1], B[j][1]) - max(B[i][0], B[j][0]) < .05 * (b - a):
                    pairs.append((i, j))
        cut = np.array([(max(B[i][0], B[j][0]) + min(B[i][1], B[j][1])) / 2 for i, j in pairs])
        pairs = [p for p, x in zip(pairs, cut) if abs(x - np.median(cut)) < .06 * (b - a)]      # the gap runs straight down the page
        rows = {round(B[i][2] / gap) for i in mine if pairs and min(B[p[0]][2] for p in pairs) - gap / 2 < B[i][2] < max(B[p[0]][2] for p in pairs) + gap / 2}
        if len(pairs) >= 3 and len(pairs) > .5 * len(rows):
            for p in pairs:
                for i in p:
                    out[i] = "verse"
        # a heading stands alone in its row, short and centred, with full lines around it
        if len(full) >= 3:
            for i in mine:
                x0, x1, y = B[i][:3]
                alone = all(j == i or abs(B[j][2] - y) > .5 * gap for j in mine)
                mid = abs((x0 + x1) / 2 - (a + b) / 2)
                if out[i] == "text" and alone and .08 * (b - a) < x1 - x0 < .55 * (b - a) and mid < .09 * (b - a):
                    out[i] = "heading"
    return out

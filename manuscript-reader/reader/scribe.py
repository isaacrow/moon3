"""New pages in the hands of real scribes: every word is taken, ink and all, from a line where the reader is sure of it.

A word nobody wrote is put together from its joined-up parts, cut from other words. Words from one page come first,
so that the hand stays the same; the rest comes from pages of the same script whose pen looks alike.
"""
from . import ROOT
import io
import json
import random
import re
import sqlite3
import threading
import time
from contextlib import closing

import numpy as np
from PIL import Image
from scipy import ndimage as nd

from .text import MARKS, skeleton

ALONE = set("اأإآٱدذرزژوؤةىء")                                      # nothing joins on after these
SURE, STOCK = .86, ROOT / "data/scribes.db"
lock = threading.Lock()
_t = {}


def plain(w):
    """The word as it is looked for: no vowel marks, no signs around it"""
    return re.sub(r"[^\u0621-\u064a\u066e-\u06d3]", "", MARKS.sub("", w))


def parts(w):
    """The joined-up parts of a word: قارئ -> قا ر ئ"""
    out = [""]
    for c in w:
        out[-1] += c
        if c in ALONE:
            out.append("")
    return [p for p in out if p]


def told(chars):
    """The letters of a line, word by word, without vowel marks"""
    words, cur = [], []
    for q in chars:
        if q[0] == " ":
            if cur:
                words.append(cur)
            cur = []
        elif not MARKS.match(q[0]):
            cur.append(q)
    return words + [cur] if cur else words


class Cutter:
    """Cuts words and parts of words out of line pictures. Keeps the lines it has opened."""
    def __init__(self):
        self.open, self.pages = {}, {}

    def line(self, key, n):
        if (key, n) in self.open:
            return self.open[key, n]
        from . import index
        from .harvest import PAGES
        r = None
        try:
            if key not in self.pages:
                self.pages[key] = json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8")), {k: json.loads(c) for k, c in index.connect().execute("select n,chars from line where page=?", (key,))}
            d, chars = self.pages[key]
            l = d["lines"][n]
            with open(PAGES / f"{key}.bin", "rb") as f:
                f.seek(l["o"])
                g = np.asarray(Image.open(io.BytesIO(f.read(l["s"]))).convert("L"), np.float32)
            mask = nd.binary_erosion(nd.binary_opening(g > 12, np.ones((5, 5))), np.ones((5, 5)), border_value=0)
            paper = g[mask]
            if paper.size > 2000:
                fill = np.where(mask, g, np.median(paper))
                bg = nd.gaussian_filter(nd.maximum_filter(nd.gaussian_filter(fill, 1), 21), 12)
                deep = np.clip((bg - fill) / np.maximum(20, bg), 0, 1) * mask
                dark = np.percentile(deep[mask], 97)
                a = np.clip((deep - .16 * dark / .5) / max(.12, dark * .8), 0, 1)
                on = a > .28
                lab, k = nd.label(on, np.ones((3, 3)))
                if k:
                    rows = nd.uniform_filter1d(on.sum(1).astype(float), 5)
                    base = int(rows.argmax())
                    edt = nd.distance_transform_edt(on)
                    pen = float(np.percentile(edt[on], 90) * 2)
                    r = dict(a=a, lab=lab, box=nd.find_objects(lab, k), size=np.bincount(lab.ravel()), base=base, pen=pen, words=told(chars.get(n) or []),
                             scale=l["cw"] / l["w"] if l.get("cw") else 1.)
        except (OSError, ValueError, KeyError, IndexError):
            r = None
        self.open[key, n] = r
        return r

    def cut(self, key, n, w, a, b):
        """Letters a..b of word w of a line -> (ink 0..1, row of the baseline) or None if it is not clean"""
        L = self.line(key, n)
        if not L:
            return None
        words = L["words"]
        if w >= len(words) or b > len(words[w]):
            return None
        W, H = L["a"].shape[1], L["a"].shape[0]
        mine = words[w][a:b]
        if min(q[3] for q in mine) < .75:
            return None
        x0, x1 = min(q[1] for q in mine) * W, max(q[2] for q in mine) * W
        # half way to the neighbours
        flat = [q for v in words for q in v]
        i, j = flat.index(mine[0]), flat.index(mine[-1])
        right = (x1 + flat[i - 1][1] * W) / 2 if i else x1 + 12
        left = (x0 + flat[j + 1][2] * W) / 2 if j + 1 < len(flat) else x0 - 12
        right, left = min(max(right, x1), x1 + 26), max(min(left, x0), x0 - 26)
        keep, spill = [], 0
        for c, s in enumerate(L["box"], 1):
            if L["size"][c] < 5 or s[1].stop < left or s[1].start > right:
                continue
            xs = np.nonzero(L["lab"][s] == c)[1] + s[1].start
            inside = ((xs >= left) & (xs <= right)).mean()
            tall = s[0].stop - s[0].start
            if s[0].stop < 11 or s[0].start < 5 and (tall < 26 or s[0].stop < L["base"] - 18) or s[0].start > H - 11 or s[0].stop > H - 4 and s[0].start > L["base"] + 6:
                continue                                             # belongs to the line above or below
            if inside > .72:
                keep.append(c)
                spill += (1 - inside) * L["size"][c]
            elif inside > .22 and L["size"][c] > 60:
                return None                                          # runs into its neighbour
        if not keep:
            return None
        m = np.isin(L["lab"], keep)
        ys, xs = np.nonzero(m)
        y0, y1, u, v = max(0, ys.min() - 2), min(H, ys.max() + 3), max(0, xs.min() - 2), min(W, xs.max() + 3)
        if v - u < .5 * (x1 - x0) or y0 > L["base"] or ys.min() < 2 and (ys < 2).sum() > 6 or (ys > H - 3).sum() > 6:
            return None
        if np.median(L["a"][m]) < .55 or len(keep) > 3 * (b - a) + 2:       # faint or in crumbs
            return None
        soft = nd.binary_dilation(m[y0:y1, u:v], iterations=1)
        return L["a"][y0:y1, u:v] * soft, L["base"] - y0, L["pen"]


def connect():
    c = sqlite3.connect(STOCK, timeout=30)
    c.executescript("""create table if not exists cut(id integer primary key, script text, t text, page text, line int, base int, pen real, scale real, ink blob);
                       create index if not exists by_t on cut(script, t);
                       create table if not exists done(page text primary key);
                       create table if not exists hand(page text primary key, script text, n int, pen real, scale real, tall real, dark real);
                       pragma journal_mode=wal;""")
    return c


def shown(a, base):
    """A cut as the reader sees it: on pale paper, in the height of a line"""
    g = np.full((120, a.shape[1] + 40), 226, np.float32)
    y = min(max(0, 72 - base), max(0, 120 - a.shape[0]))
    a = a[:120 - y]
    g[y:y + a.shape[0], 20:20 + a.shape[1]] -= a * 190
    return Image.fromarray(g.astype(np.uint8))


def collect(minutes=60., hands=60):
    """Fills the stock: every word and part of a word from the clearest pages, then what is still rare from all others."""
    from concurrent.futures import ThreadPoolExecutor
    from . import index, quiet
    from .catalog import records
    from .core import open_reader
    script = {r["id"]: r["script"] for r in records()}
    c, t0 = connect(), time.time()
    pages = {}
    for p, n, x in index.connect().execute("select page,n,text from line where conf>? and length(text)>12", (SURE,)):
        if script.get(p):
            pages.setdefault(p, []).append((n, x))
    done = {p for p, in c.execute("select page from done")}
    size = {p: sum(len(x) for _, x in L) for p, L in pages.items()}
    order, by = [], {}
    for p in sorted(size, key=size.get, reverse=True):
        by.setdefault(script[p], []).append(p)
    first = [p for s in by for p in by[s][:hands]]
    rest = [p for s in by for p in by[s][hands:]]
    random.Random(1).shuffle(rest)
    order = [p for p in first + rest if p not in done]
    have = {}
    for s, t, n in c.execute("select script,t,count(*) from cut group by script,t"):
        have[s, t] = n
    rec, lead, n, tried = open_reader(), set(first), 0, 0

    def page(p):
        cut, got, s = Cutter(), [], script[p]
        for k, _ in pages[p]:
            L = cut.line(p, k)
            if not L:
                continue
            for j, w in enumerate(L["words"]):
                t = "".join(q[0] for q in w)
                if plain(t) != t:
                    continue
                Q, a = parts(t), 0
                spots = [(t, 0, len(t))]
                if len(Q) > 1:
                    for q in Q:
                        spots.append((q, a, a + len(q)))
                        a += len(q)
                for x, a_, b_ in spots:
                    if have.get((s, x), 0) < (400 if p in lead else 14):
                        r = cut.cut(p, k, j, a_, b_)
                        if r:
                            got.append((x, k, r, L["scale"]))
            cut.open.clear()
        return p, got
    with ThreadPoolExecutor(4) as ex:
        ahead, i = [], 0
        while (i < len(order) or ahead) and time.time() - t0 < minutes * 60:
            while len(ahead) < 6 and i < len(order):
                ahead.append(ex.submit(page, order[i]))
                i += 1
            p, got = ahead.pop(0).result()
            s = script[p]
            if got:
                quiet.hold()
                R = rec.read([shown(r[0], r[1]) for _, _, r, _ in got], 48)
                tried += len(got)
                good = [(x, k, r, z) for (x, k, r, z), (y, q, _) in zip(got, R) if skeleton(y) == skeleton(x) and q > .6]
                for x, k, (a, base, pen), z in good:
                    f = io.BytesIO()
                    Image.fromarray((a * 255).astype(np.uint8)).save(f, "PNG")
                    c.execute("insert into cut(script,t,page,line,base,pen,scale,ink) values(?,?,?,?,?,?,?,?)", (s, x, p, int(k), int(base), float(pen), float(z), f.getvalue()))
                    have[s, x] = have.get((s, x), 0) + 1
                if good:
                    v = lambda f: float(np.median([f(g) for g in good]))
                    c.execute("insert or replace into hand values(?,?,?,?,?,?,?)", (p, s, len(good), v(lambda g: g[2][2]), v(lambda g: g[3]), v(lambda g: g[2][1]), v(lambda g: float(g[2][0][g[2][0] > .3].mean()))))
                n += len(good)
            c.execute("insert or replace into done values(?)", (p,))
            c.commit()
            if (i - len(ahead)) % 100 == 0:
                print(f"{i - len(ahead)}/{len(order)} pages, {n} of {tried} cuts read right, {time.time() - t0:.0f}s", flush=True)
    print("done", n, "of", tried, "cuts kept,", len(have), "words and parts,", f"{time.time() - t0:.0f}s", flush=True)


def ink_of(b):
    return np.asarray(Image.open(io.BytesIO(b)), np.float32) / 255


def png(a):
    f = io.BytesIO()
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(f, "PNG")
    return f.getvalue()


def beside(cuts, gap=16):
    """Several (ink, baseline) in one row, the first at the right"""
    up, down = max(b for _, b in cuts), max(a.shape[0] - b for a, b in cuts)
    out = np.zeros((up + down, sum(a.shape[1] for a, _ in cuts) + gap * (len(cuts) - 1)), np.float32)
    x = out.shape[1]
    for a, b in cuts:
        out[up - b:up - b + a.shape[0], x - a.shape[1]:x] = a
        x -= a.shape[1] + gap
    return out, up


def singles(minutes=20., per=5, most=90):
    """Letters standing alone. By itself one letter cannot be read for certain, so it is read between two known words."""
    from . import quiet
    from .core import open_reader
    c, rec, t0, kept, tried = connect(), open_reader(), time.time(), 0, 0
    c.execute("create table if not exists alone(page text primary key)")
    c.execute("create index if not exists by_page on cut(page)")
    have, frames = {}, {}
    for s, t, n in c.execute("select script,t,count(*) from cut where length(t)=1 group by script,t"):
        have[s, t] = n
    for p, s in c.execute("select page,script from hand where page not in (select page from alone) order by row_number() over (partition by script order by n desc)").fetchall():
        if time.time() - t0 > minutes * 60:
            break
        if s not in frames:
            r = c.execute("select ink,base from cut where script=? and t='قال' limit 1", (s,)).fetchone()
            if not r:
                continue
            frames[s] = ink_of(r[0]), whole(r[1])
        cut, got, n = Cutter(), [], {}
        from . import index
        for k, in index.connect().execute("select n from line where page=? and conf>?", (p, SURE)).fetchall():
            L = cut.line(p, k)
            for j, w in enumerate(L["words"] if L else ()):
                t, a = "".join(q[0] for q in w), 0
                if plain(t) != t:
                    continue
                for q in parts(t):
                    if len(q) == 1 and n.get(q, 0) < per and have.get((s, q), 0) < most and w[a][3] > .9:
                        r = cut.cut(p, k, j, a, a + 1)
                        if r:
                            got.append((q, k, r, L["scale"]))
                            n[q] = n.get(q, 0) + 1
                    a += len(q)
            cut.open.clear()
        if got:
            quiet.hold()
            R = rec.read([shown(*beside([frames[s], g[2][:2], frames[s]])) for g in got], 48)
            tried += len(got)
            for (t, k, (a, base, pen), z), (y, _, _) in zip(got, R):
                if skeleton(y) == "قال" + skeleton(t) + "قال" or not skeleton(t) and skeleton(y) == "قالقال":
                    c.execute("insert into cut(script,t,page,line,base,pen,scale,ink) values(?,?,?,?,?,?,?,?)", (s, t, p, int(k), int(base), float(pen), float(z), png(a)))
                    have[s, t] = have.get((s, t), 0) + 1
                    kept += 1
        c.execute("insert or replace into alone values(?)", (p,))
        c.commit()
    print("single letters:", kept, "of", tried, "kept", f"{time.time() - t0:.0f}s", {s: sum(k[0] == s for k in have) for s in frames}, flush=True)


def ending(a, x):
    """The ink of a word taken apart just before its last letter, which stands alone: (the rest, the letter), or None if they touch"""
    lab, n = nd.label(a > .25, np.ones((3, 3)))
    if n < 2:
        return None
    mine = [i for i, s in enumerate(nd.find_objects(lab), 1) if (s[1].start + s[1].stop) / 2 < x]
    if not mine or len(mine) == n:
        return None
    m = nd.binary_dilation(np.isin(lab, mine), iterations=2) & ~np.isin(lab, [i for i in range(1, n + 1) if i not in mine])
    return a * ~m, a * m


def only(a, q, pen):
    """One letter without its neighbours' crumbs: its body, and its dots when it has any. None if there is no clear body."""
    lab, n = nd.label(a > .25, np.ones((3, 3)))
    if not n:
        return None
    size, S = np.bincount(lab.ravel(), minlength=n + 1), nd.find_objects(lab)
    big = int(size[1:].argmax()) + 1
    b, more = S[big - 1], [i for i in range(1, n + 1) if i != big and size[i] > .35 * size[big]]
    if size[big] < (1.2 if q == "ء" else 2.2) * pen * pen or q not in "كةءهنفبتث" and more or q not in "كتثة" and len(more) > 1:
        return None
    keep = [big]
    for i, s in enumerate(S, 1):
        up, side = max(b[0].start - s[0].stop, s[0].start - b[0].stop), max(b[1].start - s[1].stop, s[1].start - b[1].stop)
        flat = s[1].stop - s[1].start > 3.2 * pen or s[0].start >= b[0].stop and q not in "جبي"      # dots under, only where they belong
        if i != big and q in "ةقشضخغجفنبتثيئؤظك" and up < 2.5 * pen and side < pen and not flat and size[i] > .25 * pen * pen and s[1].stop - s[1].start + s[0].stop - s[0].start < 6 * pen:
            keep.append(i)
    if q in "ةقشضخغجفنبتثظ" and len(keep) < 2 or q == "ة" and b[1].stop - b[1].start > 3.6 * pen:
        return None
    return a * (nd.binary_dilation(np.isin(lab, keep), iterations=2) & ~np.isin(lab, [i for i in range(1, n + 1) if i not in keep]))


def endings(minutes=10., per=40, tries=70):
    """Letters that stand alone at the end of words nobody doubts. Each is put on another word that ends the same:
    kept if that word still reads right. A small round letter by itself would be taken for a dot."""
    from . import quiet
    from .core import open_reader
    from .index import pack_chars
    c, rec, rng, t0 = connect(), open_reader(), random.Random(5), time.time()
    J = [(s, q) for s in ("ruqah", "nastaliq", "naskh") for q in "هةىقكسشصضخغعحجفلمنبتثيءئؤطظ"]
    for s, q in J:
        if time.time() - t0 > minutes * 60:
            break
        need = per - c.execute("select count(*) from cut where script=? and t=?", (s, q)).fetchone()[0]
        R = [r for r in c.execute("select t,page,base,pen,scale,ink from cut where script=? and t like ? and length(t)>2 and line>=0", (s, "%" + q)) if parts(r[0])[-1] == q] if need > 0 else []
        if len(R) < 2:
            continue
        rng.shuffle(R)
        quiet.hold()
        A = [(ink_of(r[5]), whole(r[2]), r) for r in R[:tries]]
        P, got = [shown(a, b) for a, b, _ in A], []
        for (a, b, r), im, (y, _, ch) in zip(A, P, rec.read(P, 48)):
            v = [v for v in pack_chars(rec, ch, im) if v[0] != " " and not MARKS.match(v[0])]
            if "".join(x[0] for x in v) != r[0]:
                continue
            x = ((v[-1][2] + v[-2][1]) / 2 if v[-2][1] > v[-1][1] else v[-1][2]) * im.width - 20
            e = ending(a, x)
            l = only(e[1], q, r[3]) if e else None
            if l is not None and np.nonzero(l.max(0) > .3)[0].max(initial=9999 if not l.any() else 0) < x + 2.2 * r[3]:
                got.append((e[0], l, b, r))
        if len(got) < 2:
            continue
        T = []
        for i, (_, l, b, r) in enumerate(got):
            for d in (1, 2):                                         # on the next two words
                rest, _, b2, r2 = got[(i + d) % len(got)]
                xs, ys = np.nonzero(l.max(0) > .2)[0], np.nonzero(l.max(1) > .2)[0]
                ws = np.nonzero(rest.max(0) > .2)[0]
                if not len(xs) or not len(ws):
                    continue
                L = l[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
                T.append((i, r2[0], L, b - ys[0], beside([(rest[:, ws[0]:ws[-1] + 1], b2), (L, b - ys[0])], 5)))
        ok = {}
        for (i, t, L, b, _), (y, sure, _) in zip(T, rec.read([shown(*x[4]) for x in T], 48)):
            if skeleton(y) == skeleton(t) and sure > .6:
                ok[i] = L, b
        for i, (L, b) in list(ok.items())[:need]:
            r = got[i][3]
            c.execute("insert into cut(script,t,page,line,base,pen,scale,ink) values(?,?,?,-2,?,?,?,?)", (s, q, r[1], int(b), float(r[3]), float(r[4]), png(L)))
        c.commit()
        print(s, q, "words", len(R), "taken apart", len(got), "good", len(ok), flush=True)


def whole(base):
    return base if isinstance(base, int) else int.from_bytes(base, "little")


def split_at(a, base, x):
    """Cuts joined writing near column x -> (right piece, left piece, height of the stroke at the cut) or None"""
    W, on = a.shape[1], a > .3
    best = None
    for u in range(max(4, int(x) - 8), min(W - 4, int(x) + 9)):
        ys = np.nonzero(on[:, u])[0]
        ys = ys[np.abs(ys - base) < 26]
        if len(ys) and ys[-1] - ys[0] < 16:
            v = len(ys) + .35 * abs(u - x)
            if best is None or v < best[0]:
                best = v, u, float(ys.mean())
    if not best:
        return None
    u, lab = best[1], nd.label(on, np.ones((3, 3)))[0]
    right = np.arange(W)[None].repeat(a.shape[0], 0) >= u
    for i, s in enumerate(nd.find_objects(lab), 1):                  # dots go whole to one side
        if s[1].start < u < s[1].stop and (s[1].stop - s[1].start) < 24 and not s[0].start <= best[2] <= s[0].stop:
            right[nd.binary_dilation(lab == i, iterations=2)] = (s[1].start + s[1].stop) / 2 >= u
    R, L = a * right, a * ~right
    x0 = max(0, np.nonzero(R.max(0) > .2)[0].min(initial=u))
    x1 = np.nonzero(L.max(0) > .2)[0].max(initial=u) + 1
    return (R, x0, u), (L, x1, u), best[2]


def join(want, script, rec, c, tries=10):
    """Parts of words that nobody wrote, joined from the beginning of one word and the end of another. Kept if they read right."""
    from .index import pack_chars
    rng = random.Random(3)
    first, last = {}, {}
    for n, t in c.execute("select id,t from cut where script=? and length(t)>1", (script,)):
        q = parts(t)
        for i in range(1, len(q[0])):
            first.setdefault(q[0][:i], []).append((n, i))
        for i in range(1, len(q[-1])):
            last.setdefault(q[-1][i:], []).append((n, len(t) - len(q[-1]) + i))
    plan, need = {}, set()
    for p in want:
        A = []
        for i in range(1, len(p)):
            x, y = first.get(p[:i]), last.get(p[i:])
            if x and y:
                A += [(rng.choice(x), rng.choice(y)) for _ in range(6)]
        rng.shuffle(A)
        plan[p] = A[:tries]
        need |= {n for (n, _), (m, _) in plan[p] for n in (n, m)}
    need, src = list(need), {}
    for i in range(0, len(need), 400):
        for n, t, page, line, base, pen, z, b in c.execute(f"select id,t,page,line,base,pen,scale,ink from cut where id in ({','.join('?' * len(need[i:i + 400]))})", need[i:i + 400]):
            src[n] = dict(t=t, page=page, base=whole(base), pen=pen, scale=z, a=ink_of(b))
    keys = list(src)
    P = [shown(src[n]["a"], src[n]["base"]) for n in keys]
    for n, im, (y, _, ch) in zip(keys, P, rec.read(P, 48)):
        q = [v for v in pack_chars(rec, ch, im) if v[0] != " " and not MARKS.match(v[0])]
        src[n]["at"] = [(v[1] * im.width - 20, v[2] * im.width - 20) for v in q] if "".join(v[0] for v in q) == src[n]["t"] else None
    made = []
    for p, A in plan.items():
        for (n, i), (m, j) in A:
            x, y = src.get(n), src.get(m)
            if not x or not y or not x["at"] or not y["at"] or i >= len(x["at"]) or j >= len(y["at"]):
                continue
            r = split_at(x["a"], x["base"], (x["at"][i - 1][0] + x["at"][i][1]) / 2)
            l = split_at(y["a"], y["base"], (y["at"][j - 1][0] + y["at"][j][1]) / 2)
            if not r or not l:
                continue
            (R, _, u), hr = r[0], r[2]
            (L, _, v), hl = l[1], l[2]
            k = float(np.clip(x["pen"] / y["pen"], .75, 1.33))
            R, L = R[:, u:], L[:, :v]
            if min(L.shape) < 3 or min(R.shape) < 3:
                continue
            L = np.asarray(Image.fromarray((L * 255).astype(np.uint8)).resize((max(2, round(L.shape[1] * k)), max(2, round(L.shape[0] * k))), Image.LANCZOS), np.float32) / 255
            off = round(hr - hl * k)                                 # the stroke goes on at the same height
            top = max(0, -off)
            H = max(top + R.shape[0], top + off + L.shape[0])
            o = np.zeros((H, L.shape[1] + R.shape[1] - 1), np.float32)
            o[top:top + R.shape[0], L.shape[1] - 1:] = R
            q = o[top + off:top + off + L.shape[0], :L.shape[1]]
            np.maximum(q, L, out=q)
            s = np.nonzero(o.max(1) > .1)[0]
            made.append((p, o[s[0]:s[-1] + 1], top + x["base"] - s[0], x))
    good = {}
    R = rec.read([shown(a, b) for _, a, b, _ in made], 48) if made else []
    for (p, a, b, x), (y, q, _) in zip(made, R):
        if skeleton(y) == skeleton(p) and q > .6:
            good.setdefault(p, []).append((q, a, b, x))
    for p, G in good.items():
        for q, a, b, x in sorted(G, key=lambda g: -g[0])[:3]:
            c.execute("insert into cut(script,t,page,line,base,pen,scale,ink) values(?,?,?,-1,?,?,?,?)", (script, p, x["page"], int(b), float(x["pen"]), float(x["scale"]), png(a)))
    c.commit()
    return set(good)


def fill(minutes=30., most=6000):
    """Joins the parts that are missing, the commonest first"""
    from . import index, quiet
    from .core import open_reader
    c, rec, t0, freq = connect(), open_reader(), time.time(), {}
    for x, in index.connect().execute("select text from line where conf>.88 and page not like 'up_%'"):
        for w in x.split():
            for p in parts(plain(w).translate(BARE)):
                if len(p) > 1:
                    freq[p] = freq.get(p, 0) + 1
    for s in ("naskh", "nastaliq", "ruqah"):
        S = {t.translate(BARE) for t, in c.execute("select distinct t from cut where script=?", (s,))}
        W = [p for p in sorted(freq, key=freq.get, reverse=True) if p not in S and freq[p] > 1][:most]
        n = 0
        for i in range(0, len(W), 150):
            if time.time() - t0 > minutes * 60 / 3 * (1 + ("naskh", "nastaliq", "ruqah").index(s)):
                break
            quiet.hold()
            n += len(join(W[i:i + 150], s, rec, c))
        print(s, len(W), "missing,", n, "joined", f"{time.time() - t0:.0f}s", flush=True)


def tidy(b, pen):
    """A cut made ready for the page: crumbs and rulings of its neighbours taken off, the ink as strong as in the others"""
    a = np.asarray(Image.open(io.BytesIO(b)), np.float32) / 255
    lab, n = nd.label(a > .25, np.ones((3, 3)))
    if n > 1:
        size = np.bincount(lab.ravel())
        big = size[1:].max()
        off = [i for i, s in enumerate(nd.find_objects(lab), 1) if size[i] < big and (size[i] < .45 * pen * pen or
               (s[0].stop - s[0].start) < .55 * pen and (s[1].stop - s[1].start) > 3 * pen)]
        if off:
            a = a * ~nd.binary_dilation(np.isin(lab, off), iterations=2) + a * np.isin(lab, [i for i in range(1, n + 1) if i not in off])
            a = np.minimum(a, 1)
    a = np.clip(a * .96 / max(.3, np.percentile(a[a > .3], 80) if (a > .3).any() else 1), 0, 1)
    f = io.BytesIO()
    Image.fromarray((a * 255).astype(np.uint8)).save(f, "PNG")
    return f.getvalue()


BARE = str.maketrans("أإآٱ", "اااا")


def hands():
    """How many words there are to write with, by script"""
    if not STOCK.exists():
        return {}
    with closing(connect()) as c:
        return {s: dict(cuts=n, words=w) for s, n, w in c.execute("select script,count(*),count(distinct t) from cut group by script")}


def write(text, script="naskh", seed=0, most=1200, rec=None):
    """rec: a reader; with it, parts nobody wrote are joined from letters on the spot and kept for the next time"""
    with closing(connect()) as c:
        r = _write(c, text, script, seed, most)
        miss = {q.translate(BARE) for w in r["words"] if w["how"] == "none" for q in parts(plain(w["t"])) if len(q) > 1} if rec and r["page"] else ()
        miss = [q for q in miss if not c.execute("select 1 from cut where script=? and t=? limit 1", (script, q)).fetchone()]
        if miss and join(miss[:60], script, rec, c):
            r = _write(c, text, script, seed, most)
        return _write(c, text, script, seed, most, True) if rec and any(w["how"] == "none" for w in r["words"]) else r


def _write(c, text, script, seed, most, lend=False):
    """A text in one scribe's words, helped out by the hands most like it.
    -> dict(words=[{t, how, bits:[number of a cut]}], ink={number: {png, base, k}}, page=whose hand)"""
    import base64
    rng = random.Random(seed)
    W = [w for w in text.split() if w][:most]
    P = [plain(w) for w in W]
    want = {p for p in P if p}
    want |= {q for p in list(want) for q in parts(p)}
    want |= {q.translate(BARE) for q in want}                       # many scribes leave the hamza out
    found = {}
    L = sorted(want)
    for i in range(0, len(L), 400):
        for r in c.execute(f"select id,t,page,pen,scale from cut where script=? and t in ({','.join('?' * len(L[i:i + 400]))})", (script, *L[i:i + 400])):
            found.setdefault(r[1], []).append(r)
    H = {p: v for p, *v in c.execute("select page,pen,scale,tall,dark from hand where script=? and n>5", (script,))}
    if not H or not found and not lend:
        return dict(words=[dict(t=w, how="none", bits=[]) for w in W], ink={}, page=None)
    cover = {}
    for t, R in found.items():
        for p in {r[2] for r in R}:
            cover[p] = cover.get(p, 0) + (3 if t in P else 1)
    if lend:                                                         # a part this script lacks is lent by a scribe of another
        no = [p for p in P if p and p not in found and p.translate(BARE) not in found]
        lack = list({q.translate(BARE) for p in no for q in parts(p) if q not in found and q.translate(BARE) not in found})
        for s in [s for s in ("naskh", "nastaliq", "ruqah") if s != script]:
            L = [q for q in lack if q not in found]
            for i in range(0, len(L), 400):
                for r in c.execute(f"select id,t,page,pen,scale from cut where script=? and t in ({','.join('?' * len(L[i:i + 400]))})", (s, *L[i:i + 400])):
                    found.setdefault(r[1], []).append(r)
        lent = {r[0] for q in lack for r in found.get(q, ())}
        own = set(H)
        H |= {p: v for p, *v in c.execute("select page,pen,scale,tall,dark from hand where n>5")}
    else:
        lent, own = set(), set(H)
    top = sorted((p for p in cover if p in own), key=lambda p: -cover[p])[:12] or sorted(own)[:12]
    main = top[seed % len(top)]
    m = H[main]
    far = {p: 2.5 * abs(np.log(v[0] / m[0])) + abs(np.log(v[2] / m[2])) + 1.5 * abs(v[3] - m[3]) for p, v in H.items()}

    def pick(t):
        R = found.get(t) or found.get(t.translate(BARE))
        if not R:
            return None
        own = [r for r in R if r[2] == main]
        if own:
            return rng.choice(own)
        R = sorted(R, key=lambda r: far.get(r[2], 9))
        return R[0] if rng.random() < .6 else rng.choice(R[:3])

    out, use = [], {}
    for w, p in zip(W, P):
        r = pick(p) if p else None
        B = [r] if r else [pick(q) for q in parts(p)]
        how = "none" if not B or None in B else "whole" if r else "parts"
        B = B if how != "none" else []
        for b in B:
            v = H.get(b[2], m)                                       # every line picture has its own height: back to one size
            use[b[0]] = b[4] / v[1] * (m[0] / v[0]) ** .5
        out.append(dict(t=w, how=how, bits=[b[0] for b in B], lent=any(b[0] in lent for b in B), own=all(b[2] == main for b in B)))
    ink, I = {}, list(use)
    for i in range(0, len(I), 400):
        for n, base, b in c.execute(f"select id,base,ink from cut where id in ({','.join('?' * len(I[i:i + 400]))})", I[i:i + 400]):
            ink[n] = dict(png=base64.b64encode(tidy(b, m[0])).decode(), base=base if isinstance(base, int) else int.from_bytes(base, "little"), k=round(float(min(1.5, max(.65, use[n]))), 3))
    return dict(words=out, ink=ink, page=main, pen=m[0], hands=len(top))


if __name__ == "__main__":
    import sys
    what, m = (sys.argv + ["collect"])[1], float((sys.argv + ["", "30"])[2] or 30)
    dict(collect=collect, singles=singles, endings=endings, fill=fill)[what](m)

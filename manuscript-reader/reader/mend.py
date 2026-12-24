"""Pages the reader doubts, looked at again from other sides.

python -m reader.mend            every page it is less than 75% sure of
python -m reader.mend KEY ...    only these

- A page photographed sideways is recognised by reading a few lines in each position; it gets an upright copy
  (data/turned), the picture itself is never touched.
- Notes written aslant in the margin are found by turning the page under the line finder. A line found that way is
  added only if it reads well and nothing already lies there.
"""
from . import ROOT, quiet
import json
import math
import sys
import time

import numpy as np
from PIL import Image

from .harvest import PAGES

TURNED, DONE = ROOT / "data/turned", ROOT / "data/mended.json"
ASLANT = (40, -40, 90, -90)
PARTS = 3


def sure(out):
    p = [p for t, p, _ in out if len(t) > 5]
    return sum(p) / len(p) if p else 0


def upright(im, find, rec):
    """0, 90, 180 or 270: how far the page must be turned to stand upright"""
    from .core import crop_lines
    got = {}
    small = im.copy()
    small.thumbnail((1800, 1800))
    for a in (0, 90, 270, 180):
        x = small.rotate(a, expand=True)
        C = [c for c, _ in crop_lines(x, find(x)) if c.width > 3 * c.height][:16]
        o = rec.read(C, 16)
        got[a] = (sure(o), sum(len(t) for t, p, _ in o if p > .7))
        if got[0][0] > .8:
            return 0, got
    a = max(got, key=lambda k: got[k][0] * min(1, got[k][1] / 60))
    return (a if a and got[a][0] > got[0][0] + .1 and got[a][1] > (60 if got[0][1] > 10 else 14) else 0), got


def back(points, a, size, big):
    """Points on a page turned by a degrees -> points on the page itself"""
    t = math.radians(a)
    x, y = np.array(points, float).T - np.array([[big[0] / 2], [big[1] / 2]])
    X = x * math.cos(t) - y * math.sin(t) + size[0] / 2
    Y = x * math.sin(t) + y * math.cos(t) + size[1] / 2
    return [[int(min(size[0] - 1, max(0, u))), int(min(size[1] - 1, max(0, v)))] for u, v in zip(X, Y)]


def aslant(im, d, texts, find, rec, least=.72):
    """-> [(picture, baseline, outline, reading)] of lines that run in other directions"""
    from PIL import ImageDraw
    from .core import crop_lines
    taken = Image.new("L", (im.width // 4 + 1, im.height // 4 + 1))
    g, q = ImageDraw.Draw(taken), lambda P: [(x / 4, y / 4) for x, y in P]
    for n, l in enumerate(d["lines"]):
        if len(l["poly"]) > 2 and texts.get(n, ("", 0))[1] > .7 and len(texts[n][0]) > 5:
            g.polygon(q(l["poly"]), fill=255)
    new = []
    for a in ASLANT:
        x = im.rotate(a, expand=True, resample=Image.BICUBIC, fillcolor=tuple(int(v) for v in np.median(np.asarray(im.resize((64, 64))).reshape(-1, 3), 0)))
        C = [(c, l) for c, l in crop_lines(x, find(x)) if c.width > 3 * c.height]
        for (c, l), r in zip(C, rec.read([c for c, _ in C], 16)):
            if r[1] >= least and len(r[0].replace(" ", "")) >= 8:
                new.append((r[1] * min(30, len(r[0])), c, back(l.baseline, a, im.size, x.size), back(l.boundary, a, im.size, x.size), r))
    out = []
    for _, c, base, poly, r in sorted(new, key=lambda v: -v[0]):
        m = Image.new("L", taken.size)
        ImageDraw.Draw(m).polygon(q(poly), fill=255)
        m, t = np.asarray(m) > 0, np.asarray(taken) > 0
        if m.sum() and (m & t).sum() / m.sum() < .3:
            g.polygon(q(poly), fill=255)
            out.append((c, base, poly, r))
    return out


FLIPPED = ROOT / "data/flipped.json"


def topsy(keys=None):
    """Lines written upside down: a strip that says nothing as it is but reads well turned round is kept turned round."""
    from . import careful, index
    from .harvest import page_crops
    from .pack import small
    from .teach import write_page
    from .core import open_reader
    from .library import corrections
    c, rec, t, n = index.connect(), open_reader(), time.time(), 0
    said = json.loads(FLIPPED.read_text(encoding="utf-8")) if FLIPPED.exists() else {}
    fixed = {k for k, _ in corrections()}
    K = {}
    for k, i in c.execute("select page,n from line where text='' or conf<.5"):
        K.setdefault(k, []).append(i)
    K = {k: v for k, v in K.items() if k not in fixed and k not in said and (keys is None or k in keys)}
    todo = list(K)
    print(len(todo), "pages", flush=True)

    def batch(ks):
        P, J, R = {}, [], []
        for k in ks:
            try:
                d, _, ims = page_crops(k)
            except (OSError, ValueError, KeyError):
                continue
            P[k] = d, ims
            for i in K[k]:
                if i < len(ims) and ims[i].width > 2.5 * ims[i].height and ims[i].width > 90 and not d["lines"][i].get("hidden"):
                    J.append((k, i))
                    R.append(ims[i].transpose(Image.ROTATE_180))
        return P, J, R
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:
        jobs, ahead = [todo[i:i + 40] for i in range(0, len(todo), 40)], []
        for q in range(len(jobs)):
            while len(ahead) < 3 and q + len(ahead) < len(jobs):     # never more than three batches in memory
                ahead.append(ex.submit(batch, jobs[q + len(ahead)]))
            P, J, R = ahead.pop(0).result()
            quiet.please(45)
            got = {}
            for (k, i), im, (x, p, ch) in zip(J, R, rec.read(R, 24)):
                if p >= .72 and len(x.replace(" ", "")) >= 6 and " " in x.strip():
                    got.setdefault(k, []).append((i, im))
            for k in P:
                said.setdefault(k, [])
            for k, L in got.items():
                d, ims = P[k]
                now = dict(c.execute("select n,conf from line where page=? and text!=''", (k,)))
                L = [(i, im) for i, im in L if now.get(i, 0) < .5]
                if not L:
                    continue
                blob = (PAGES / f"{k}.bin").read_bytes()
                for i, im in L:
                    l = d["lines"][i]
                    said[k].append(dict(n=i, **{x: l[x] for x in ("o", "s", "w", "cw", "base")}))
                    j, w = small(im)
                    l.update(o=len(blob), s=len(j), w=w, cw=im.width, base=l["base"][::-1], flipped=True)
                    blob += j
                write_page(k, d, blob)
                ims = page_crops(k)[2]
                index.save(c, rec, k, ims, careful.read(rec, ims), careful=True)
                n += len(L)
            f = FLIPPED.with_suffix(".part")
            f.write_text(json.dumps(said), encoding="utf-8")
            f.replace(FLIPPED)
            if q % 10 == 9:
                print(f"{(q + 1) * 40} pages, {n} lines turned round, {time.time() - t:.0f}s", flush=True)
    print("done", n, "lines turned round", f"{time.time() - t:.0f}s", flush=True)


def page(key, path, find, rec):
    """-> what was done"""
    from . import careful, index
    from .core import crop_lines, open_page
    from .harvest import page_crops
    from .pack import small
    from .teach import write_page
    d, c, did = json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8")), index.connect(), []
    im = open_page(d["path"])
    touched = any(l.get("added") or l.get("hidden") for l in d["lines"]) or d.get("rows") or key in corrected()       # corrections are kept by line number
    turn, got = (0, None) if touched or d.get("turned") else upright(im, find, rec)
    if turn:
        TURNED.mkdir(exist_ok=True)
        im = im.rotate(turn, expand=True)
        im.save(TURNED / f"{key}.jpg", quality=93)
        from .lines import make
        make(key, TURNED / f"{key}.jpg", find)
        d = dict(json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8")), turned=turn, before=str(path))
        write_page(key, d, (PAGES / f"{key}.bin").read_bytes())
        did.append(f"turned {turn}")
        (ROOT / "cache/thumbs" / f"{key}.jpg").unlink(missing_ok=True)      # a small picture made again when it is next shown
        ims = page_crops(key)[2]
        index.save(c, rec, key, ims, careful.read(rec, ims), careful=True)
    texts = {n: (t, p) for n, t, p in c.execute("select n,text,conf from line where page=?", (key,))}
    if texts and max(texts) >= len(d["lines"]):
        return did
    good = lambda out: sum(len(t) for t, p, _ in out if p > .7)
    if not touched and not d.get("turned") and im.height > im.width:  # one page, not two facing ones
        #                         # large writing that fell to pieces: whole rows, if they read better
        from .quran import recut, rows
        R = rows(key, d)
        if 5 <= len(R) <= 24 and len(d["lines"]) > 1.6 * len(R):
            new = careful.read(rec, [small_(r[0]) for r in R])
            whole = sum(p > .68 and len(t) > 10 for t, p, _ in new) >= .8 * len(new)       # nearly every row is a line of writing
            if whole and good(new) > 1.25 * sum(len(t) for t, p in texts.values() if p > .7) and sure(new) > .6 and recut(key, d):
                index.save(c, rec, key, page_crops(key)[2], new, careful=True)
                return [f"{len(R)} whole rows"]
    more = aslant(im, d, texts, find, rec)
    if more:
        blob = (PAGES / f"{key}.bin").read_bytes()
        for crop, base, poly, _ in more:
            j, w = small(crop)
            d["lines"].append(dict(o=len(blob), s=len(j), w=w, cw=crop.width, base=base, poly=poly, aslant=True))
            blob += j
        write_page(key, d, blob)
        ims = page_crops(key)[2]
        index.save(c, rec, key, ims, careful.read(rec, ims), careful=True)
        did.append(f"{len(more)} slanted lines")
    return did


def finished():
    out = {}
    for f in DONE.parent.glob("mended*.json"):
        out.update(json.loads(f.read_text(encoding="utf-8")))
    return out


def corrected():
    from . import library
    if not library.CJ.exists():
        return set()
    with open(library.CJ, encoding="utf-8") as f:
        return {json.loads(l)["page"] for l in f if l.strip()}


def small_(im):
    import io
    from .pack import small
    return Image.open(io.BytesIO(small(im)[0])).convert("L")


def main():
    import os
    import torch
    from . import index
    from .core import LineFinder, open_reader
    if sys.argv[1:2] == ["--topsy"]:
        return topsy(set(sys.argv[2:]) or None)
    done = finished()
    part = int(sys.argv[2]) if sys.argv[1:2] == ["--part"] else None
    mine = DONE if part is None else DONE.with_name(f"mended.{part}.json")
    if part is None and not sys.argv[1:]:                           # most of the work is cutting, not reading: three at a time
        import subprocess
        P = [subprocess.Popen([sys.executable, "-X", "utf8", "-u", "-W", "ignore", "-m", "reader.mend", "--part", str(i)], cwd=ROOT) for i in range(PARTS)]
        if any([p.wait() for p in P]):
            sys.exit(1)
        return
    if part is None:
        K = [k for a in sys.argv[1:] for k, in index.connect().execute("select page from page where page like ?", (a,))]
    else:
        import zlib
        K = [k for k, in index.connect().execute("select page from page where conf<.75 order by conf desc") if k not in done and zlib.crc32(k.encode()) % PARTS == part]
        done = {k: v for k, v in done.items() if zlib.crc32(k.encode()) % PARTS == part}
    find, rec, t = LineFinder(), open_reader(), time.time()
    print(len(K), "pages", flush=True)
    for i, k in enumerate(K):
        quiet.hold()
        try:
            p = json.loads((PAGES / f"{k}.json").read_text(encoding="utf-8"))["path"]
            done[k] = page(k, p, find, rec)
        except (OSError, ValueError, StopIteration) as e:
            done[k] = [f"not possible: {e}"[:120]]
        if done[k] or sys.argv[1:]:
            print(k, done[k], f"{time.time() - t:.0f}s", flush=True)
        if i % 10 == 9 or i == len(K) - 1:
            f = mine.with_suffix(".part")
            f.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            os.replace(f, mine)
            torch.cuda.empty_cache()
    print("done", len(K), f"{time.time() - t:.0f}s")


if __name__ == "__main__":
    main()

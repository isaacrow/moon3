"""Pages of a Quran teach the reader: their text is known, only its place on the lines is not.

python -m reader.quran            every added Quran is found, laid on its lines and packed as lessons (quran.jsonl)

1. Which stretch of the Quran a page holds is voted for by pieces of what was read, then checked against its neighbours.
2. Consecutive words are given to consecutive lines so that the reader's own scores for the whole page are best.
   Even a reader that gets half the letters wrong settles this, because the words must follow one another.
"""
from . import ROOT
import json
import re
import sys
import time
from collections import Counter, defaultdict

import numpy as np
import torch

from .careful import stretched
from .finds import QURAN, rasm
from .text import MARKS, clean, distance, skeleton, visual

G, MOST = 5, 15
WIDER = 1.3                                                         # vowel signs make these lines tall, so their letters come out small


def words():
    """The Quran as it is written by hand: the old spelling, without vowel marks."""
    out = []
    for s in json.loads((QURAN / "uthmani.json").read_text(encoding="utf-8"))["data"]["surahs"]:
        for a in s["ayahs"]:
            t = a["text"].replace("\ufeff", "").replace("ٱ", "ا").replace("\u0640", "")
            t = clean(MARKS.sub("", re.sub("[\u0670\u06e5\u06e6\u06d6-\u06ed\u0653-\u065f]", "", t)))
            out += [(s["number"], a["numberInSurah"], w) for w in t.split() if skeleton(w)]
    return out


def real_lines(d):
    """Vowel signs and stains are often taken for lines; of those lying on one another the longest is kept."""
    L = []
    for n, l in enumerate(d["lines"]):
        b = np.array(l["base"], float)
        L.append((n, b[:, 0].min(), b[:, 0].max(), b[:, 1].mean()))
    if not L:
        return []
    wide = np.percentile([b - a for _, a, b, _ in L], 95)
    big = sorted((l for l in L if l[2] - l[1] > .3 * wide), key=lambda l: l[1] - l[2])
    gap = np.median(np.diff(sorted(l[3] for l in big if l[2] - l[1] > .6 * wide))) if len(big) > 3 else 60
    keep = []
    for l in big:
        if all(abs(l[3] - k[3]) > .45 * max(gap, 30) for k in keep):
            keep.append(l)
    return [l[0] for l in sorted(keep, key=lambda l: l[3])]


def rows(key, d):
    """Large, widely spaced writing falls to pieces in the line finder. One block of writing with even rows is cut again,
    each row whole: -> [(picture, baseline, outline)] or [] where the page is not like that"""
    from .core import open_page
    from PIL import Image
    use = real_lines(d)
    if len(use) < 5:
        return []
    B = [np.array(d["lines"][n]["base"], float) for n in use]
    y = np.array([b[:, 1].mean() for b in B])
    gap = np.median(np.diff(y))
    lo, hi = np.percentile([b[:, 0].min() for b in B], 15), np.percentile([b[:, 0].max() for b in B], 85)
    lean = np.median([np.polyfit(b[:, 0], b[:, 1], 1)[0] for b in B if len(b) > 1 and np.ptp(b[:, 0]) > .5 * (hi - lo)] or [0])
    mid = (lo + hi) / 2
    c = sorted(float(np.mean(b[:, 1] - lean * (b[:, 0] - mid))) for b in B)
    full = [c[0]]
    for v in c[1:]:                                                 # a row nobody found lies where the even rows leave a hole
        k = round((v - full[-1]) / gap)
        if k > 3 or k < 1:
            continue
        full += [full[-1] + (v - full[-1]) * i / k for i in range(1, k + 1)]
    im, out = open_page(d["path"]), []
    up, down, pad = .74 * gap, .42 * gap, .25 * gap
    lo, hi = max(0, lo - pad), min(im.width - 1, hi + pad)
    h, w = round(up + down), round(hi - lo)
    for v in full:
        at = lambda x: v + lean * (x - mid)
        s = im.transform((w, h), Image.AFFINE, (1, 0, lo, lean, 1, at(lo) - up), Image.BICUBIC)
        out.append((s, [[round(lo), round(at(lo))], [round(hi), round(at(hi))]],
                    [[round(x), round(at(x) + e)] for x, e in ((lo, -up), (hi, -up), (hi, down), (lo, down))]))
    return out


def recut(key, d):
    """Writes the whole rows in place of the pieces; the pieces are kept aside once."""
    from .harvest import PAGES
    from .pack import small
    if d.get("rows"):
        return True
    from .mend import corrected
    if key in corrected():                                          # corrections are kept by line number
        return False
    R = rows(key, d)
    if not R:
        return False
    old = ROOT / "data/pages_before"
    old.mkdir(exist_ok=True)
    for x in ("json", "bin"):
        if not (old / f"{key}.{x}").exists():
            (old / f"{key}.{x}").write_bytes((PAGES / f"{key}.{x}").read_bytes())
    blob, L = b"", []
    for im, base, poly in R:
        j, w = small(im)
        L.append(dict(o=len(blob), s=len(j), w=w, cw=im.width, base=base, poly=poly))
        blob += j
    from .teach import write_page
    write_page(key, dict(d, lines=L, rows=True), blob)
    return True


def where(text, grams):
    r = rasm(text)
    v = Counter()
    for i in range(len(r) - G + 1):
        for x in grams.get(r[i:i + G], ())[:60]:
            v[(x - i) // 40] += 1
    if not v:
        return 0, 0
    b = max(v, key=lambda k: v[k] + v.get(k + 1, 0))
    return v[b] + v.get(b + 1, 0), b * 40


def lay(lps, W, codec, skip=2.):
    """lps: scores of each line. W: the words of the stretch. -> [(first word, end word, score per letter) or None]"""
    c2l = {k: v[0] for k, v in codec.c2l.items() if len(v) == 1}
    n, m = len(lps), len(W)
    ids = [[c2l[c] for c in visual(w) if c in c2l] for w in W]
    space = c2l.get(" ")
    best = np.zeros((n + 1, m + 1))
    back = {}
    for i, lp in enumerate(lps):
        T, free = len(lp), float(lp.max(1).values.sum())
        letters = max(4, T / 5)
        C = []
        for a in range(m):
            y = []
            for b in range(a + 1, min(m, a + MOST) + 1):
                w = ids[b - 1]
                y = w + ([space] if y and space else []) + y         # the scores run from left to right
                if len(y) * 1.8 > T:
                    break
                if len(y) > .45 * letters:
                    C.append((a, b, y))
        S = {}
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        L = lp.to(dev)
        for k in range(0, len(C), 600):
            c = C[k:k + 600]
            ls = torch.nn.functional.ctc_loss(L[:, None].expand(-1, len(c), -1), torch.tensor([v for x in c for v in x[2]], device=dev), torch.full((len(c),), T),
                                              torch.tensor([len(x[2]) for x in c]), reduction="none", zero_infinity=False).cpu().numpy()
            for (a, b, y), l in zip(c, ls):
                S[a, b] = -float(l) - free if np.isfinite(l) else -1e6
        new = best[i] - skip * letters                               # this line is something else
        frm = [None] * (m + 1)
        for (a, b), s in S.items():
            if best[i][a] + s > new[b]:
                new[b], frm[b] = best[i][a] + s, (a, s)
        best[i + 1], back[i] = new, frm
    e = int(np.argmax(best[n]))
    total, out = best[n][e], [None] * n
    for i in range(n - 1, -1, -1):
        f = back[i][e]
        if f:
            size = sum(map(len, W[f[0]:e]))
            out[i], e = (f[0], e, f[1] / max(1, size)), f[0]
    return total, out


def main():
    from .core import open_reader
    from .harvest import PAGES, page_crops
    from .pack import Packer
    from . import careful, index, quiet, teach
    c, Q, rec = index.connect(), words(), open_reader()
    f, at = "", []
    for i, (_, _, w) in enumerate(Q):
        f += rasm(w)
        at += [i] * len(rasm(w))
    grams = defaultdict(list)
    for i in range(len(f) - G + 1):
        grams[f[i:i + G]].append(i)
    grams = dict(grams)
    texts = defaultdict(list)
    for k, t in c.execute("select page,text from line where page like 'up~_%' escape '~' order by page,n"):
        texts[k].append(t)
    books = defaultdict(list)
    for k in sorted(texts):
        books[teach.group(k)[0]].append((k, *where(" ".join(texts[k]), grams)))
    p, t0, seen = Packer("quran"), time.time(), Counter()
    for b, K in books.items():
        sure = [(i, x) for i, (_, v, x) in enumerate(K) if v >= 25]
        if len(sure) < max(8, .25 * len(K)):
            continue
        # the places must rise from page to page: the longest rising run
        run = []
        for i, x in sure:
            j = max((j for j in range(len(run)) if 0 < x - run[j][1] < 1500 * (i - run[j][0])), key=lambda j: run[j][2], default=None)
            run.append((i, x, 1 + (run[j][2] if j is not None else 0), j))
        j, chain = max(range(len(run)), key=lambda j: run[j][2]), {}
        while j is not None:
            chain[run[j][0]] = run[j][1]
            j = run[j][3]
        print(b, len(K), "pages,", len(sure), "placed,", len(chain), "in a row", flush=True)
        if len(chain) < max(8, .3 * len(sure)):
            continue
        I = sorted(chain)
        spots = np.interp(range(len(K)), I, [chain[i] for i in I])
        last = None
        for i, (k, v, _) in enumerate(K):
            if i < I[0] or i > I[-1]:
                continue
            quiet.hold()
            d, raw, ims = page_crops(k)
            if not recut(k, d):
                continue
            d, raw, ims = page_crops(k)
            use = range(len(ims))
            index.save(c, rec, k, ims, careful.read(rec, ims), careful=True)       # the old reading belonged to the pieces
            m = at[int(min(len(at) - 1, max(0, spots[i])))]
            a, z = (max(0, m - 70), m + 190) if i in chain else (max(0, m - 140), m + 280)
            if last and last[0] == i - 1:
                a, z = max(0, last[1] - 12), last[1] + 170
            total, out = lay(rec.log_probs([stretched(ims[n], WIDER) for n in use], 16), [w for *_, w in Q[a:z]], rec.codec)
            good = [(n, o) for n, o in zip(use, out) if o]
            fine = [o for _, o in good if o[2] > -1.5]
            seen["pages"] += 1
            if len(fine) < .6 * len(use):
                seen["pages not placed"] += 1
                last = None
                continue
            last = (i, a + good[-1][1][1])
            for n, (x, y, s) in good:
                seen["lines"] += 1
                if s > -1.5:
                    p.add(raw[n], ims[n].width, " ".join(w for *_, w in Q[a + x:a + y]), "val" if i % 7 == 3 else "train", page=k, line=n, fit=round(s, 2), sura=Q[a + x][0], verse=Q[a + x][1])
            if i % 20 == 0:
                print(i, dict(seen), "kept", p.n, f"{time.time() - t0:.0f}s", flush=True)
    print(dict(seen), "kept", p.n, f"{time.time() - t0:.0f}s")
    p.close()


if __name__ == "__main__":
    main()

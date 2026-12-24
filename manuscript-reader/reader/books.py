"""Which typed book is on each page, and what do its lines really say?

python -m reader.books pack      squeeze the OpenITI texts to bare letters (once)
python -m reader.books match     find every page's passages in them (needs readings: reader.index)
python -m reader.books label     give matched lines their printed words -> training source 'matched'

After Smith et al. 2023 (ACDC): letter n-grams find the place, alignment proves it.
"""
from . import ROOT
import argparse
import csv
import json
import re
import sqlite3
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numba import njit

from .text import clean, skeleton

SRC = ROOT / "data/public/openiti-texts"
DIR = ROOT / "data/books"
DB = DIR / "matches.db"
K = 12                                                              # letters per n-gram


def _table():
    t, names = np.full(65536, 255, np.uint8), {c: i for i, c in enumerate("ابتثجحخدذرزسشصضطظعغفقكلمنهوي", 1)}
    for c in [*range(0x621, 0x64B), *range(0x66E, 0x6D4), 0x6D5]:
        s = skeleton(chr(c))
        if len(s) == 1 and s.isalpha():
            t[c] = names.get(s, 29)                                 # rare letters share one code; 5 bits in all
    return t


TABLE = _table()


def codes(s):
    """Text -> (letter codes, index of each in the UTF-16 text)."""
    a = np.frombuffer(s.encode("utf-16-le", "replace"), np.uint16)
    c = TABLE[a]
    i = np.flatnonzero(c != 255)
    return c[i], i


def _raw(z, name):
    s = z.read(name).decode("utf-8", "replace")
    k = s.find("#META#Header#End#")
    return s[k + 17:] if k >= 0 else s


def pack():
    csv.field_size_limit(10 ** 9)
    meta = {r["version_uri"]: r for r in csv.DictReader(open(SRC / "meta.tsv", encoding="utf-8"), delimiter="\t")}
    DIR.mkdir(parents=True, exist_ok=True)
    out, at, t = [], 0, time.time()
    with zipfile.ZipFile(SRC / "texts.zip") as z:
        names = {re.sub(r"\.(completed|mARkdown|inProgress|txt)$", "", n.rsplit("/", 1)[-1]): n for n in z.namelist() if not n.endswith("/")}
    todo = [(u, names[u]) for u in meta if u in names]
    print(len(todo), "of", len(meta), "books found in the archive", flush=True)
    import threading
    loc = threading.local()

    def one(j):
        if not hasattr(loc, "z"):
            loc.z = zipfile.ZipFile(SRC / "texts.zip")
        return j, codes(_raw(loc.z, j[1]))[0]

    with open(DIR / "letters.part", "wb") as f, ThreadPoolExecutor(4) as ex:
        for a in range(0, len(todo), 64):
            for (u, n), c in ex.map(one, todo[a:a + 64]):
                m = meta[u]
                f.write(c.tobytes())
                out.append(dict(uri=u, file=n, at=at, n=len(c), title=clean(m["title_ar"].split("::")[0]) or m["title_lat"],
                                author=clean(m["author_ar"].split("::")[0]) or m["author_lat"], died=m["date"].split(".")[0], lang=m["language"],
                                ocr=m["uncorrected_OCR"] == "True"))
                at += len(c)
            if a % 1280 == 0:
                print(a, f"{at / 1e9:.2f} G letters {time.time() - t:.0f}s", flush=True)
    (DIR / "letters.part").replace(DIR / "letters.bin")
    (DIR / "books.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print("packed", len(out), f"{at / 1e9:.2f} G letters {time.time() - t:.0f}s")


@njit(nogil=True)
def _grams(c, k):
    out, v, mask = np.zeros(max(0, len(c) - k + 1), np.uint64), np.uint64(0), np.uint64((1 << (5 * k)) - 1)
    for i in range(len(c)):
        v = ((v << np.uint64(5)) | np.uint64(c[i] & 31)) & mask
        if i >= k - 1:
            out[i - k + 1] = v
    return out


@njit(nogil=True)
def _scan(c, k, bits, keys, first, cap):
    """Places in a book whose n-gram occurs on some page. -> (book position, index into keys)"""
    pos, idx, n = np.zeros(cap, np.int64), np.zeros(cap, np.int64), 0
    v, mask = np.uint64(0), np.uint64((1 << (5 * k)) - 1)
    for i in range(len(c)):
        v = ((v << np.uint64(5)) | np.uint64(c[i] & 31)) & mask
        if i < k - 1:
            continue
        h = (v * np.uint64(0x9E3779B97F4A7C15)) >> np.uint64(34)     # 30 bits
        if not (bits[h >> np.uint64(3)] >> (h & np.uint64(7))) & 1:
            continue
        b = v >> np.uint64(5 * k - 16)                               # narrow by the first 16 bits, then halve
        lo, hi = first[b], first[b + np.uint64(1)]
        while lo < hi:
            m = (lo + hi) >> 1
            if keys[m] < v:
                lo = m + 1
            else:
                hi = m
        if lo < len(keys) and keys[lo] == v:
            if n == cap:
                break
            pos[n], idx[n] = i - k + 1, lo
            n += 1
    return pos[:n], idx[:n]


@njit(nogil=True)
def _tally(c, k, bits, keys, first, seen):
    """How often each n-gram occurs in the books (threads may lose a count now and then; that is fine)."""
    v, mask = np.uint64(0), np.uint64((1 << (5 * k)) - 1)
    for i in range(len(c)):
        v = ((v << np.uint64(5)) | np.uint64(c[i] & 31)) & mask
        if i < k - 1:
            continue
        h = (v * np.uint64(0x9E3779B97F4A7C15)) >> np.uint64(34)
        if (bits[h >> np.uint64(3)] >> (h & np.uint64(7))) & 1:
            b = v >> np.uint64(5 * k - 16)
            lo, hi = first[b], first[b + np.uint64(1)]
            while lo < hi:
                m = (lo + hi) >> 1
                if keys[m] < v:
                    lo = m + 1
                else:
                    hi = m
            if lo < len(keys) and keys[lo] == v:
                seen[lo] += 1


def _bits(keys):
    bits = np.zeros(1 << 27, np.uint8)
    h = (keys * np.uint64(0x9E3779B97F4A7C15)) >> np.uint64(34)
    np.bitwise_or.at(bits, h >> np.uint64(3), (np.uint8(1) << (h & np.uint64(7)).astype(np.uint8)))
    return bits, np.searchsorted(keys, np.arange(65537, dtype=np.uint64) << np.uint64(5 * K - 16))


@njit(nogil=True, cache=True)
def _fit(a, b):
    """Best place of line a in passage b. -> (errors, first, last, longest gap) in b's positions."""
    n, m = len(a), len(b)
    D = np.zeros((n + 1, m + 1), np.int32)
    for i in range(1, n + 1):
        D[i, 0] = i
        for j in range(1, m + 1):
            D[i, j] = min(D[i - 1, j - 1] + (a[i - 1] != b[j - 1]), D[i - 1, j] + 1, D[i, j - 1] + 1)
    j = int(np.argmin(D[n]))
    cost, i, last, gap, g, kind = D[n, j], n, j - 1, 0, 0, 0
    while i:
        if j and D[i, j] == D[i - 1, j - 1] + (a[i - 1] != b[j - 1]):
            i, j, g, kind = i - 1, j - 1, 0, 0
        elif D[i, j] == D[i - 1, j] + 1:
            i, g, kind = i - 1, (g + 1 if kind == 1 else 1), 1
        else:
            j, g, kind = j - 1, (g + 1 if kind == 2 else 1), 2
        gap = max(gap, g)
    return cost, j, last, gap


def allowed(n):
    """How wrong a line of n letters may be before chance could explain the match."""
    return .4 if n >= 24 else .3 if n >= 14 else .15 if n >= 9 else -1


def pages():
    """page -> list of (line number, letter codes)"""
    c, out = sqlite3.connect(ROOT / "data/readings.db", timeout=30), {}
    for p, n, t in c.execute("select page,n,text from line order by page,n"):
        out.setdefault(p, []).append((n, codes(t)[0]))
    return out


def match():
    books, letters, t = json.loads((DIR / "books.json").read_text(encoding="utf-8")), np.memmap(DIR / "letters.bin", np.uint8, "r"), time.time()
    P = pages()
    names = list(P)
    G, W, Q = [], [], []
    for w, p in enumerate(names):
        g = _grams(np.concatenate([c for _, c in P[p]] or [np.zeros(0, np.uint8)]), K)
        G.append(g), W.append(np.full(len(g), w, np.int32)), Q.append(np.arange(len(g), dtype=np.int32))
    G, W, Q = map(np.concatenate, (G, W, Q))
    o = np.argsort(G, kind="stable")
    G, W, Q = G[o], W[o], Q[o]
    keys, start, cnt = np.unique(G, return_index=True, return_counts=True)
    ok = cnt <= 60                                                   # formulas on every page say nothing
    keys, start, cnt = keys[ok], start[ok], cnt[ok]
    bits, first = _bits(keys)
    seen = np.zeros(len(keys), np.int32)
    part = 40_000_000
    with ThreadPoolExecutor(6) as ex:
        for n, _ in enumerate(ex.map(lambda a: _tally(np.array(letters[a:a + part]), K, bits, keys, first, seen), range(0, len(letters), part))):
            if n % 30 == 0:
                print(f"counting phrases {n * part / len(letters):.0%} {time.time() - t:.0f}s", flush=True)
    ok = (seen > 0) & (seen <= 150)                                  # stock phrases prove nothing
    keys, start, cnt = keys[ok], start[ok], cnt[ok]
    bits, first = _bits(keys)
    print(len(names), "pages", len(keys), f"n-grams {time.time() - t:.0f}s", flush=True)

    def one(bi):
        b = books[bi]
        pos, idx = _scan(np.asarray(letters[b["at"]:b["at"] + b["n"]]), K, bits, keys, first, 4_000_000)
        if not len(pos):
            return []
        c = cnt[idx]
        e = np.repeat(np.arange(len(pos)), c)
        off = np.arange(len(e)) - np.repeat(np.cumsum(c) - c, c)
        j = start[idx][e] + off
        w, q, x = W[j].astype(np.int64), Q[j].astype(np.int64), pos[e]
        out = {}
        for shift in (0, 300):                                      # two sets of overlapping diagonals
            key = w << 34 | ((x - q + 20000 + shift) // 600)
            s = np.lexsort((q, key))
            kk, qq, xx = key[s], q[s], x[s]
            new = np.r_[True, (kk[1:] != kk[:-1]) | (qq[1:] != qq[:-1])]
            u, a, n = np.unique(kk[new], return_index=True, return_counts=True)
            lo = np.flatnonzero(new)
            for v, i, m in zip(u[n >= 4], a[n >= 4], n[n >= 4]):
                z = lo[i:i + m]
                if qq[z[-1]] - qq[z[0]] < 16:
                    continue
                d = int(np.median(xx[z] - qq[z]))
                pg = int(v >> 34)
                k2 = (pg, d // 900)
                if k2 not in out or out[k2][0] < m:
                    out[k2] = (int(m), d, bi)
        return [(pg, *v) for (pg, _), v in out.items()]

    cand = {}
    with ThreadPoolExecutor(6) as ex:
        for n, r in enumerate(ex.map(one, range(len(books)))):
            for pg, m, d, bi in r:
                cand.setdefault(pg, []).append((m, d, bi))
            if n % 2000 == 0:
                print("books searched", n, f"{time.time() - t:.0f}s", flush=True)
    print(len(cand), "pages have a possible place", f"{time.time() - t:.0f}s", flush=True)

    def verify(pg):
        L = P[names[pg]]
        size = sum(len(c) for _, c in L)
        res = []
        for m, d, bi in sorted(cand[pg], reverse=True)[:14]:
            b, at, got = books[bi], 0, []
            for n, c in L:
                if len(c) >= 9:
                    lo = max(0, d + at - 700)
                    x = np.asarray(letters[b["at"] + lo:b["at"] + min(b["n"], d + at + len(c) + 700)])
                    if len(x) >= len(c) // 2:
                        e, f, l, g = _fit(c, x)
                        if e / len(c) <= allowed(len(c)):
                            got.append((n, round(e / len(c), 3), lo + f, lo + l + 1, g, len(c)))
                at += len(c)
            if got:
                ch = sum(g[5] for g in got)
                res.append((ch, sum(g[1] * g[5] for g in got) / ch, bi, got))
        res.sort(key=lambda r: (-r[0] * (1 - r[1])))
        keep, seen = [], set()
        for ch, e, bi, got in res:
            if ch >= 60 and len(got) >= 2 and bi not in seen:
                seen.add(bi)
                keep.append((books[bi]["uri"], round(ch / max(1, size), 3), round(e, 3), len(got), got))
        return names[pg], keep[:5]

    c, new = sqlite3.connect(DB, timeout=120), []                    # changed in one go: the open app keeps the old list until then
    make = ("create table match(page text, rank int, uri text, share real, err real, n int, lines text, primary key(page, rank)) without rowid")
    found = 0
    with ThreadPoolExecutor(5) as ex:
        for i, (p, keep) in enumerate(ex.map(verify, sorted(cand))):
            found += bool(keep)
            new += [(p, r, *k[:4], json.dumps(k[4])) for r, k in enumerate(keep)]
            if i % 1000 == 0:
                print("pages checked", i, "found", found, f"{time.time() - t:.0f}s", flush=True)
    c.execute("begin immediate")
    c.execute("drop table if exists match")
    c.execute(make)
    c.executemany("insert into match values(?,?,?,?,?,?,?)", new)
    c.commit()
    big = c.execute("select count(*), sum(share>=.3), sum(share>=.6), sum(n) from match where rank=0").fetchone()
    print(f"found: {big[0]} pages; {big[1]} with at least 30% of their letters, {big[2]} with 60%; {big[3]} lines  {time.time() - t:.0f}s")


JUNK = re.compile(r"PageV\w+P\w+|ms\d+|@\w+|[A-Za-z0-9٠-٩۰-۹_]+|[^\w\s\u064b-\u0652]")


class Texts:
    """The printed words behind letter positions."""

    def __init__(self):
        self.z, self.b, self.c = zipfile.ZipFile(SRC / "texts.zip"), None, {}
        self.b = {b["uri"]: b for b in json.loads((DIR / "books.json").read_text(encoding="utf-8"))}

    def words(self, uri, a, b, snap=True):
        """Printed text of letters a..b, borders moved to the nearest word edge."""
        if uri not in self.c:
            if len(self.c) > 6:
                self.c.pop(next(iter(self.c)))
            s = _raw(self.z, self.b[uri]["file"])
            self.c[uri] = (s.encode("utf-16-le", "replace"), codes(s)[1])
        raw, idx = self.c[uri]
        a, b = max(0, a), min(len(idx), b)
        if b <= a:
            return ""
        get = lambda i, j: raw[max(0, int(i)) * 2:int(j) * 2].decode("utf-16-le", "replace")
        edge = lambda i: i <= 0 or i >= len(idx) or re.search(r"\s", get(idx[i - 1] + 1, idx[i])) is not None
        if snap:
            for d in (0, -1, 1, -2, 2, -3, 3):
                if edge(a + d):
                    a = max(0, a + d)
                    break
            for d in (0, 1, -1, 2, -2, 3, -3):
                if edge(b + d):
                    b = min(len(idx), b + d)
                    break
        return clean(JUNK.sub(" ", get(idx[a], idx[b - 1] + 1)))


def label(worst=.35):
    from .catalog import records
    from .harvest import key_of, page_crops
    from .pack import Packer
    from .text import cer
    split = {key_of(r, i): (r["split"], r["script"]) for r in records() for i in range(len(r["files"]))}
    c, T, t, n = sqlite3.connect(DB), Texts(), time.time(), 0
    best = {}
    for p, u, share, lines in c.execute("select page,uri,share,lines from match where share>=.12"):
        if p in split and not T.b[u]["ocr"]:
            for ln, e, a, b, gap, size in json.loads(lines):
                if e <= min(worst, allowed(size)) and gap < 4 and (e, -share) < best.get((p, ln), ((9, 0),))[0]:
                    best[p, ln] = ((e, -share), u, a, b, size)
    read = {(p, k): s for p, k, s in sqlite3.connect(ROOT / "data/readings.db").execute("select page,n,skel from line")}
    by = {}
    for (p, ln), v in best.items():
        by.setdefault(v[1], []).append((p, ln, v))
    out = {}
    for u, items in by.items():                                      # one book at a time
        for p, ln, (k, _, a, b, size) in items:
            s = T.words(u, a, b)
            near = (T.words(u, a - 45, a).split()[1:], T.words(u, b, b + 45).split()[:-1])     # the outermost word may be cut
            r = re.sub(r"\d", "", read[p, ln])
            if s and (e := cer(skeleton(s), r)) <= worst:
                out.setdefault(p, []).append((ln, s, round(e, 3), u, near))
    from .core import open_reader
    from .edges import settle
    print(sum(map(len, out.values())), "lines; now their first and last words", f"{time.time() - t:.0f}s", flush=True)
    k, rec, pages, longer, shorter = Packer("matched"), open_reader(), list(out.items()), 0, 0
    for at in range(0, len(pages), 25):
        todo = []
        for p, L in pages[at:at + 25]:
            _, raw, ims = page_crops(p)
            todo += [(p, raw[ln], ims[ln], ln, s, e, u, near) for ln, s, e, u, near in L]
        fixed = settle(rec, [x[2] for x in todo], [(x[7][0], x[4].split(), x[7][1]) for x in todo])
        for (p, raw, im, ln, s, e, u, _), (w, i, j) in zip(todo, fixed):
            longer += (i > 0) + (j > 0)
            shorter += (i < 0) + (j < 0)
            k.add(raw, im.width, " ".join(w), split[p][0], script=split[p][1], page=p, line=ln, err=e, book=u)
            n += 1
        if at % 500 == 0:
            print(f"{at}/{len(pages)} pages {time.time() - t:.0f}s", flush=True)
    print("line ends made longer", longer, "shorter", shorter)
    k.close()
    print("matched lines", n, "on", len(out), f"pages {time.time() - t:.0f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["pack", "match", "label"])
    globals()[ap.parse_args().what]()

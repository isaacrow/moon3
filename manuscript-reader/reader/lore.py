"""Which Arabic and Persian words exist and which follow each other: counted from the typed books on the disk.

python -m reader.lore      counts them once into data/lore.npz and data/lore.txt (needs data/public/openiti-texts)
"""
import json
import math
import random
import re
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import ROOT
from .text import FOLD, MARKS

OUT, WORDS = ROOT / "data/lore.npz", ROOT / "data/lore.txt"
WORD = re.compile(r"[\u0621-\u063a\u0641-\u064a\u066e-\u06d3]+")
VOCAB, CHUNK = 700_000, 1_500_000
_m = {}


def fold(w):
    return w.translate(FOLD) or w


def pick(n=2400):
    """Books from every century, at most a million and a half letters of each"""
    books = [b for b in json.loads((ROOT / "data/books/books.json").read_text(encoding="utf-8")) if b["n"] > 20000 and not b["ocr"]]
    random.Random(4).shuffle(books)
    rare = [b for b in books if b["lang"] != "ara"]
    return [b["file"] for b in rare[:400] + [b for b in books if b["lang"] == "ara"][:n]]


def _texts(files):
    with zipfile.ZipFile(ROOT / "data/public/openiti-texts/texts.zip") as z:
        for f in files:
            with z.open(f) as h:
                s = h.read(2 * CHUNK).decode("utf-8", "ignore")
            k = s.find("#META#Header#End#")
            yield WORD.findall(MARKS.sub("", re.sub(r"\n~~", " ", s[max(0, k):])))


def _count(files):
    c = Counter()
    for W in _texts(files):
        c.update(W)
    return Counter({w: n for w, n in c.items() if n > 1})


def _pairs(a):
    files, ids = a
    out = []
    for W in _texts(files):
        v = np.array([ids.get(fold(w), 0) for w in W], np.uint64)
        if len(v) > 1:
            p = (v[:-1] << np.uint64(32)) | v[1:]
            out.append(p[(v[:-1] > 0) & (v[1:] > 0)])
    k, n = np.unique(np.concatenate(out), return_counts=True)
    return k[n > 1], n[n > 1].astype(np.uint32)                      # a pair seen once in a dozen million words is noise


def build(workers=2):
    t, F = time.time(), pick()
    parts = [F[i::48] for i in range(48)]
    with ProcessPoolExecutor(workers) as ex:
        c = Counter()
        for x in ex.map(_count, parts):
            c.update(x)
        print(f"{sum(c.values()) / 1e6:.0f} M words, {len(c):,} spellings, {time.time() - t:.0f}s", flush=True)
        n, best = Counter(), {}
        for w, k in c.most_common():
            f = fold(w)
            n[f] += k
            best.setdefault(f, w)                                    # the commonest spelling of the word
        V = [w for w, k in n.most_common(VOCAB) if k >= 4]
        ids = {w: i + 1 for i, w in enumerate(V)}
        K, N = np.zeros(0, np.uint64), np.zeros(0, np.uint32)
        size = sum(n.values())
        del c
    for p in parts:                                                  # one after the other: this part needs memory
        k, m = _pairs((p, ids))
        at = np.minimum(np.searchsorted(K, k), max(0, len(K) - 1))
        old = K[at] == k if len(K) else np.zeros(len(k), bool)
        N[at[old]] += m[old]
        K, N = np.concatenate([K, k[~old]]), np.concatenate([N, m[~old]])
        o = np.argsort(K)
        K, N = K[o], N[o]
    keep = N >= 3
    np.savez(OUT, pairs=K[keep], times=N[keep], words=np.array([n[w] for w in V], np.uint32), total=size)
    WORDS.write_text("\n".join(f"{w}\t{best[w]}" for w in V), encoding="utf-8")
    print(f"{len(V):,} words, {int(keep.sum()):,} pairs, {time.time() - t:.0f}s")


def load():
    if "ids" not in _m:
        z = np.load(OUT)
        L = [x.split("\t") for x in WORDS.read_text(encoding="utf-8").split("\n")]
        _m.update(ids={w: i + 1 for i, (w, _) in enumerate(L)}, best=[None] + [b for _, b in L], n=np.concatenate([[0], z["words"]]).tolist(), pairs=z["pairs"], times=z["times"], total=int(z["total"]))
    return _m


def ready():
    return OUT.exists() and WORDS.exists()


def pair(a, b):
    m = load()
    k = np.uint64((a << 32) | b)
    i = int(np.searchsorted(m["pairs"], k))
    return int(m["times"][i]) if i < len(m["pairs"]) and m["pairs"][i] == k else 0


def score(text, lost=-17.):
    """How likely the words of a line are, one after the other (log). An unknown word costs more the longer it is."""
    m, s, last = load(), 0., 0
    for w in WORD.findall(MARKS.sub("", text)):
        i = m["ids"].get(fold(w), 0)
        if i:
            one = (m["n"][i] + .5) / m["total"]
            if last:
                k = 3.                                               # how much the single word is trusted beside the pair
                one = (pair(last, i) + k * one * 20) / (m["n"][last] + k * 20)
            s += math.log(one)
        else:
            s += lost - .6 * max(0, len(w) - 4)
        last = i
    return s


if __name__ == "__main__":
    build()
    for x in sys.argv[1:] or ["بسم الله الرحمن الرحيم", "بسم الله الرحمن الرجيم", "الحمد لله رب العالمين", "الحمد لله زب العالمين"]:
        print(x, round(score(x), 1))

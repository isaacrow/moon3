"""How common each word is, and each pair of neighbours, counted in the typed books.  python -m reader.common [books]

Helps to choose between readings that look alike. Never used to change what the reader saw.
"""
from . import ROOT
import json
import random
import re
import sys
import time
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .books import DIR, SRC, _raw
from .text import MARKS, skeleton

F = ROOT / "data/common.npz"
BITS = 25
_c = {}


def code(w):
    return zlib.crc32(w.encode())


def pair(a, b):
    """Slot of a pair of neighbours (codes as uint64 arrays or ints)."""
    m = np.uint64(0xFFFFFFFFFFFFFFFF)
    x = (np.uint64(a) * np.uint64(0x9E3779B97F4A7C15) + np.uint64(b) * np.uint64(0xC2B2AE3D27D4EB4F)) & m if np.isscalar(a) else a * np.uint64(0x9E3779B97F4A7C15) + b * np.uint64(0xC2B2AE3D27D4EB4F)
    return x >> np.uint64(64 - BITS)


def count(names):
    z, sk, one, two, raw = zipfile.ZipFile(SRC / "texts.zip"), {}, {}, np.zeros(1 << BITS, np.uint32), {}
    for n in names:
        c = []
        for w in re.findall(r"[\u0621-\u06d5\u0610-\u061a\u064b-\u065f\u0670]+", _raw(z, n)):
            k = sk.get(w)
            if k is None:
                s = skeleton(w)
                k = sk[w] = (s, code(s)) if s else ("", 0)
            raw[w] = raw.get(w, 0) + 1
            if k[0]:
                one[k[0]] = one.get(k[0], 0) + 1
                c.append(k[1])
        c = np.array(c, np.uint64)
        with np.errstate(over="ignore"):
            np.add.at(two, pair(c[:-1], c[1:]).astype(np.int64), 1)
    spelt = {}                                                       # how each word is really written, without vowel marks
    for w, n in raw.items():
        d = spelt.setdefault(sk[w][0], {})
        w = MARKS.sub("", w)
        d[w] = d.get(w, 0) + n
    return one, two, spelt


def main(n=500):
    t = time.time()
    B = [b for b in json.loads((DIR / "books.json").read_text(encoding="utf-8")) if not b["ocr"] and 20_000 < b["n"] < 1_500_000]
    fa = [b for b in B if "per" in b["lang"] or "fa" in b["lang"]]
    pick = [b["file"] for b in random.Random(1).sample(B, min(n, len(B))) + fa[:60]]
    one, two, spelt = {}, np.zeros(1 << BITS, np.uint32), {}
    with ProcessPoolExecutor(2) as ex:
        for a, b, c in ex.map(count, [pick[::2], pick[1::2]]):
            for w, k in a.items():
                one[w] = one.get(w, 0) + k
            two += b
            for w, d in c.items():
                e = spelt.setdefault(w, {})
                for x, k in d.items():
                    e[x] = e.get(x, 0) + k
    W = [(w, k) for w, k in one.items() if k >= 3 and len(w) < 20]
    np.savez_compressed(F, words=np.array([w for w, _ in W]), spelt=np.array([max(spelt[w], key=spelt[w].get) for w, _ in W]), n=np.array([k for _, k in W], np.uint32), two=two.clip(0, 65535).astype(np.uint16), all=sum(one.values()))
    print(len(pick), "books", sum(one.values()), "words", len(W), "different", len(fa), "Persian", f"{time.time() - t:.0f}s")


def table():
    if not _c and F.exists():
        d = np.load(F)
        _c.update(one=dict(zip(d["words"].tolist(), d["n"].tolist())), spelt=dict(zip(d["words"].tolist(), d["spelt"].tolist())), two=d["two"], all=int(d["all"]))
    return _c


def likely(words, i, options):
    """Log-probability of each option (bare letters) at place i between its neighbours."""
    t = table()
    if not t:
        return [0.] * len(options)
    V, out = len(t["one"]), []
    two = lambda a, b: int(t["two"][int(pair(code(a), code(b)))])
    p, q = skeleton(words[i - 1]) if i else "", skeleton(words[i + 1]) if i + 1 < len(words) else ""
    for o in options:
        u = (t["one"].get(o, 0) + .05) / t["all"]
        l = np.log((two(p, o) + 60 * u) / (t["one"].get(p, 0) + 60)) if p else np.log(u)
        r = np.log((two(o, q) + 60 * (t["one"].get(q, 0) + .05) / t["all"]) / (t["one"].get(o, 0) + 60)) if q else 0
        out.append(float(l + r))
    return out


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))

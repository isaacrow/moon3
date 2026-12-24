"""Counts which letters this reader takes for which, for the search.  python tools/slips.py
From half of the pages of known text kept aside from training; the other half showed that it helps."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from reader import index
from reader.books import codes
from reader.library import SLIPS
from reader.train import load

rows, c, A = load("mine", "val") + load("matched", "val"), index.connect(), []
half = set(sorted({r["page"] for r in rows})[::2])
for r in rows:
    x = c.execute("select text from line where page=? and n=?", (r["page"], r["line"])).fetchone()
    if x and x[0] and r["page"] in half:
        A.append((r["t"], x[0]))
K = 32
M, D, I, N = np.zeros((K, K)), np.zeros(K), np.zeros(K), np.zeros(K)
for t, x in A:
    a, b = codes(t)[0].astype(int), codes(x)[0].astype(int)
    n, m = len(a), len(b)
    d = np.zeros((n + 1, m + 1), int)
    d[:, 0], d[0] = range(n + 1), range(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i, j] = min(d[i - 1, j - 1] + (a[i - 1] != b[j - 1]), d[i - 1, j] + 1, d[i, j - 1] + 1)
    if d[n, m] > .35 * n:                                            # the label belongs to another line
        continue
    i, j = n, m
    while i or j:
        if i and j and d[i, j] == d[i - 1, j - 1] + (a[i - 1] != b[j - 1]):
            M[a[i - 1], b[j - 1]] += 1
            N[a[i - 1]] += 1
            i, j = i - 1, j - 1
        elif i and d[i, j] == d[i - 1, j] + 1:
            D[a[i - 1]] += 1
            N[a[i - 1]] += 1
            i -= 1
        else:
            I[b[j - 1]] += 1
            j -= 1
p = (M + .3) / (N[:, None] + .3 * K)
S = -np.log(p)
right = np.diag(S).copy()
S = np.maximum(0, S - right[:, None])
np.fill_diagonal(S, 0)
D, I = np.maximum(.3, -np.log((D + .3) / (N + .3 * K)) - right), -np.log((I + .3) / max(1, N.sum()))
q = N > 50
one = np.median(S[q][:, q][~np.eye(q.sum(), dtype=bool)])            # an unusual slip costs 1
np.savez(SLIPS, S=(S / one).astype("f4"), D=(D / one).astype("f4"), I=(I / one).astype("f4"))
print(len(A), "lines", int(N.sum()), "letters; cheapest slips:")
L = "؟ابتثجحخدذرزسشصضطظعغفقكلمنهوي؟؟؟"
print(*[f"{L[i]}>{L[j]} {S[i, j] / one:.2f}" for i, j in sorted(((i, j) for i in range(K) for j in range(K) if i != j and N[i] > 50), key=lambda v: S[v])[:14]], sep="  ")

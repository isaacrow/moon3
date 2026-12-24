"""Find a known passage inside noisy line readings and hand each line its true words."""
import re

import numpy as np
from numba import njit

from .text import cer, skeleton


def _skel_map(s):
    """Skeleton string plus, for each skeleton letter, its index in s."""
    chars, idx = [], []
    for i, c in enumerate(s):
        for x in skeleton(c):
            chars.append(x)
            idx.append(i)
    return "".join(chars), idx


@njit(cache=True)
def _locate(a, b):
    n, m = len(a), len(b)
    D = np.zeros((n + 1, m + 1), np.int32)
    for i in range(1, n + 1):
        D[i, 0] = i
        for j in range(1, m + 1):
            D[i, j] = min(D[i - 1, j - 1] + (a[i - 1] != b[j - 1]), D[i - 1, j] + 1, D[i, j - 1] + 1)
    j = int(np.argmin(D[n]))
    cost, i, where = D[n, j], n, np.full(n, -1, np.int32)
    while i:
        if j and D[i, j] == D[i - 1, j - 1] + (a[i - 1] != b[j - 1]):
            where[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif D[i, j] == D[i - 1, j] + 1:
            i -= 1
        else:
            j -= 1
    return cost, where


def locate(needle, hay):
    """Best approximate place of needle in hay. -> (cost, [hay index or None per needle char])"""
    if not len(needle) or not len(hay):
        return len(needle), [None] * len(needle)
    c, w = _locate(np.array([ord(x) for x in needle], np.int32), np.array([ord(x) for x in hay], np.int32))
    return int(c), [None if x < 0 else int(x) for x in w]


def label_lines(part, readings, max_page=0.5, max_line=0.35):
    """readings: list of decoded (text, conf, chars) in reading order.

    -> (page_cer, [(line_no, label, first_char, last_char, line_cer)])
    first/last_char are positions in the line's `chars` in reading order, so a line that
    only partly belongs to the passage can be cropped to that part.
    """
    hay, owner = [], []
    for ln, (_, _, chars) in enumerate(readings):
        logical = [(k, c[0]) for k, c in enumerate(chars)][::-1]     # visual -> right-to-left
        for k, c in logical:
            for x in skeleton(c):
                hay.append(x)
                owner.append((ln, k))
    needle, idx = _skel_map(part)
    cost, where = locate(needle, hay)
    page = cost / max(1, len(needle))
    if page > max_page:
        return page, []
    # words -> line, by majority of their letters
    got = {}
    for w in re.finditer(r"\S+", part):
        hits = [owner[where[q]] for q, i in enumerate(idx) if w.start() <= i < w.end() and where[q] is not None]
        if not hits:
            continue
        lines = [h[0] for h in hits]
        ln = max(set(lines), key=lines.count)
        e = got.setdefault(ln, [w.start(), w.end(), []])
        e[1] = w.end()
        e[2] += [h[1] for h in hits if h[0] == ln]
    out = []
    for ln, (a, b, ks) in sorted(got.items()):
        label = part[a:b]
        lo, hi = min(ks), max(ks)                                     # visual positions
        seen = skeleton("".join(c[0] for c in readings[ln][2][lo:hi + 1][::-1]))
        ref = skeleton(label)
        if len(ref) < 6:
            continue
        e = cer(seen, ref)
        if e <= max_line:
            out.append((ln, label, lo, hi, e))
    return page, out


@njit(cache=True)
def _place(lp, y, eps):
    """Viterbi: anything* + label + anything*. States: 0 = before, 1..2L+1 = blank/letter/blank..., 2L+2 = after."""
    T, L = lp.shape[0], len(y)
    S = 2 * L + 3
    INF = -1e18
    V = np.full(S, INF)
    B = np.zeros((T, S), np.int16)
    V[0] = 0.0
    for t in range(T):
        star = -1e18
        for c in range(lp.shape[1]):
            star = max(star, lp[t, c])
        star -= eps
        N = np.full(S, INF)
        for s in range(S):
            best, frm = V[s], s
            if s == S - 1:
                for q in (s - 1, s - 2):
                    if V[q] > best:
                        best, frm = V[q], q
                e = star
            elif s == 0:
                e = star
            elif s % 2:                                    # blank between letters
                if V[s - 1] > best:
                    best, frm = V[s - 1], s - 1
                e = lp[t, 0]
            else:                                          # letter s/2 - 1
                k = s // 2 - 1
                if V[s - 1] > best:
                    best, frm = V[s - 1], s - 1
                if s >= 4 and y[k] != y[k - 1] and V[s - 2] > best:
                    best, frm = V[s - 2], s - 2
                if s == 2 and V[0] > best:
                    best, frm = V[0], 0
                e = lp[t, y[k]]
            N[s] = best + e
            B[t, s] = frm
        V = N
    s = S - 1
    for q in (S - 2, S - 3):
        if V[q] > V[s]:
            s = q
    first, last, cost, n = T, -1, 0.0, 0
    for t in range(T - 1, -1, -1):
        if 0 < s < S - 1:
            if s % 2 == 0:
                first = t
                last = max(last, t)
        s = B[t, s]
    return first, last


def span(lp, labels, chars):
    """Where the labelled words sit in the line: (first step, last step, mean log score of the letters), with the
    borders moved half-way to the neighbouring ink."""
    a, b = _place(lp, np.array(labels, np.int64), .02)
    if b < a:
        return None
    T = len(lp)
    before = [c[2] for c in chars if c[2] < a and c[0].strip()]
    after = [c[1] for c in chars if c[1] > b and c[0].strip()]
    left = (before[-1] + a) / 2 if before else 0
    right = (after[0] + b) / 2 + 1 if after else T
    return left, right

"""Two copies of one passage, word against word.

What other collation tools leave to the scholar is said here from the start: is a difference in the manuscripts, or only in the reading?
Same shape without dots, or few letters off where the reader was unsure, counts as a probable misreading.
"""
from .finds import rasm
from .teach import spans, vocabulary
from .text import distance, skeleton

GAP = .62
_words = None


def words(p):
    """The page's words in order with their place on the line -> [(text, line, x0, x1, certainty)]"""
    out = []
    for l in p["lines"]:
        if l.get("fixed"):
            t = l["fixed"].split()
            n = max(1, sum(len(w) + 1 for w in t))
            at = 0
            for w in t:                                             # a corrected line has no letter places: share it out from the right
                out.append((w, l["n"], 1 - (at + len(w)) / n, 1 - at / n, 1.0))
                at += len(w) + 1
        else:
            out += [(w, l["n"], a, b, c) for w, a, b, c in spans(l["chars"])]
    return [w for w in out if skeleton(w[0])]


def _far(a, b, memo):
    k = (a, b)
    if k not in memo:
        m = max(len(a), len(b))
        least = 1 - sum(min(a.count(x), b.count(x)) for x in set(a)) / m    # it cannot be nearer than the letters they share
        memo[k] = 0. if a == b else least if least > .5 else distance(a, b) / m
    return memo[k]


def align(A, B):
    """The best shared stretch of two word lists -> [(i or None, j or None)]"""
    a, b, memo = [skeleton(w[0]) for w in A], [skeleton(w[0]) for w in B], {}
    n, m = len(a), len(b)
    S, T, best = [[0.] * (m + 1) for _ in range(n + 1)], [[0] * (m + 1) for _ in range(n + 1)], (0, 0, 0)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            w = min(len(a[i - 1]), len(b[j - 1]), 5) / 3            # a long word that agrees says more than a short one
            o = [(0, 0), (S[i - 1][j - 1] + w * (1 - 2.2 * _far(a[i - 1], b[j - 1], memo)), 1), (S[i - 1][j] - GAP, 2), (S[i][j - 1] - GAP, 3)]
            S[i][j], T[i][j] = max(o)
            if S[i][j] > best[0]:
                best = (S[i][j], i, j)
    out, (_, i, j) = [], best
    while T[i][j]:
        t = T[i][j]
        out.append((i - 1 if t != 3 else None, j - 1 if t != 2 else None))
        i, j = i - (t != 3), j - (t != 2)
    return out[::-1]


def _known():
    if _words is None:
        globals()["_words"] = {w for L, _ in vocabulary().values() for w in L}
    return _words


def verdict(x, y):
    """x, y: lists of words standing against each other."""
    s, t = skeleton("".join(w[0] for w in x)), skeleton("".join(w[0] for w in y))
    if s == t:
        return "same"
    if not s or not t:
        return "one"
    if rasm(s) == rasm(t):
        return "look"
    sure = min(w[4] for w in x + y)
    e = distance(s, t)
    if sure < .6 or e <= max(1, len(max(s, t, key=len)) * .34) and sure < .97:
        return "look"
    known = _known()                                                # something that is no word at all was misread, not written
    return "real" if not known or all(skeleton(w[0]) in known for w in x + y) else "look"


def run(p, q):
    A, B = words(p), words(q)
    rows = align(A, B)
    if sum(i is not None and j is not None for i, j in rows) < 5:
        raise ValueError("These two pages share too few words to compare.")
    # neighbours that do not agree are judged together: words are often joined in one copy and apart in the other
    out, k = [], 0
    while k < len(rows):
        i, j = rows[k]
        x, y = [A[i]] if i is not None else [], [B[j]] if j is not None else []
        if x and y and skeleton(x[0][0]) == skeleton(y[0][0]):
            out.append(("same", x, y))
            k += 1
            continue
        done = False
        for size in (3, 2):
            part = rows[k:k + size]
            X, Y = [A[a] for a, _ in part if a is not None], [B[b] for _, b in part if b is not None]
            if len(part) == size and X and Y and len(X) != len(Y) and verdict(X, Y) in ("same", "look") and verdict([X[0]], [Y[0]]) != "same":
                out.append((verdict(X, Y), X, Y))
                k, done = k + size, True
                break
        if not done:
            out.append((verdict(x, y), x, y))
            k += 1
    w = lambda L: [dict(t=v[0], n=v[1], a=round(v[2], 4), b=round(v[3], 4), sure=round(v[4], 2)) for v in L]
    count = {v: sum(o[0] == v for o in out) for v in ("same", "look", "real", "one")}
    return dict(rows=[dict(v=v, x=w(x), y=w(y)) for v, x, y in out], count=count)

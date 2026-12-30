"""Both readers together: each looks at a line in several widths, every reading proposed by any look is scored by all
looks of both readers and by which letters usually follow which, and the best one stays.

python -m reader.together tune | check      weights from half the pages kept aside for choices | the held-back manuscripts
"""
import json
import sys
import time
from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np

from . import ROOT, lore, quiet
from .careful import letters, stretched

LOOKS = dict(large=(1., 1.08, 1.18), fast=(1., 1.14))
WEIGHTS = ROOT / "models/mine/together.json"
ROOM = 6000                                                         # other programs use the graphics card too


def ready():
    from . import two
    return two.ready() and WEIGHTS.exists()


def fits(rec):
    """Both readers can stand in for this one: it is the one for everything, and there is a graphics card"""
    import torch
    from .core import BEST_MODEL
    return ready() and str(rec.name) == str(BEST_MODEL) and torch.cuda.is_available() and rec.dev != "cpu"


def readers():
    from . import two
    R = {n: two.reader(n) for n in LOOKS}
    for r in R.values():
        r.room = ROOM
    return R


def proposals(R, crops, bs=16, looks=None):
    """-> per line [(text, confidence, chars, [score of large, of fast, language, length])]; the first is the large reader's plain reading"""
    from .combine import ctc_scores, plain
    crops = [c.convert("L") for c in crops]
    P = {n: [R[n].log_probs([stretched(c, s) for c in crops], bs) for s in LOOKS[n]] for n in LOOKS}
    lm, out = letters(), []
    if looks is not None:
        looks.extend(P["large"])
    for i in range(len(crops)):
        seen = {}
        for n in LOOKS:
            T = len(P[n][0][i])
            for p in P[n]:
                t, c, ch = R[n].decode(p[i])
                if t not in seen:
                    k = T / max(1, len(p[i]))                        # back to the places on the line as it is
                    seen[t] = (t, c, ch if k == 1 else [[x, a * k, (b + 1) * k - 1, q] for x, a, b, q in ch], n)
        T = list(seen)
        if len(T) == 1:
            out.append([(*seen[T[0]], [0., 0., 0., 0.])])
            continue
        V = [np.mean([ctc_scores(p[i], [x or " " for x in T], R[n].codec) for p in P[n]], 0) for n in LOOKS]
        out.append([(*seen[t], [float(V[0][j]), float(V[1][j]), lm.score(plain(t)) if t else -50., len(t)]) for j, t in enumerate(T)])
    return out


LETTERS = "ابتثجحخدذرزسشصضطظعغفقكلمنهوي"


LOOK_ALIKE = ("بتثني", "جحخ", "دذر", "رزو", "سش", "صض", "طظ", "عغ", "فق", "كل", "فقمهع", "نلا", "وفق", "يس")
_twin = {c: "".join(sorted({x for g in LOOK_ALIKE if c in g for x in g} - {c})) for c in LETTERS}


@lru_cache(20000)
def _near(f, far, least):
    """-> ([words one letter away, or two words run together], {words with a second letter easily mistaken})"""
    m = lore.load()
    ids, n = m["ids"], m["n"]
    C = {f[:i] + f[i + 1:] for i in range(len(f))} | {f[:i] + c + f[i + 1:] for i in range(len(f)) for c in LETTERS} | {f[:i] + c + f[i:] for i in range(len(f) + 1) for c in LETTERS}
    two = set()
    if far and 5 <= len(f) <= 9:
        two = {c[:i] + x + c[i + 1:] for c in C if len(c) == len(f) for i in range(len(c)) for x in _twin.get(c[i], "")}
        two = {c for c in two if c in ids and n[ids[c]] >= 8 * least} - C
    C = {c for c in C if c != f and c in ids and n[ids[c]] >= least} | two
    C |= {f"{f[:i]} {f[i:]}" for i in range(2, len(f) - 1) if min(n[ids.get(f[:i], 0)], n[ids.get(f[i:], 0)]) >= 40 * least}
    return C, two


def near_words(w, before, after, most=14, least=12, far=True):
    """Words of the books close to this one in letters, those that fit their neighbours first"""
    m = lore.load()
    f, ids, n = lore.fold(w), m["ids"], m["n"]
    if len(f) < 3:
        return []
    C, two = _near(f, far, least)
    a, b = ids.get(lore.fold(before), 0), ids.get(lore.fold(after), 0)

    def fits(c):
        x = [ids[y] for y in c.split()]
        return np.log(min(n[y] for y in x)) + 2.5 * np.log1p((lore.pair(a, x[0]) if a else 0) + (lore.pair(x[-1], b) if b else 0)) - 6 * (len(x) - 1) - 3 * (c in two)
    return [" ".join(m["best"][ids[y]] for y in c.split()) for c in sorted(C, key=fits, reverse=True)[:most]]


def odd(a, w, b):
    """A word of the books that is rare and never stands beside these neighbours there"""
    m = lore.load()
    a, w, b = (m["ids"].get(lore.fold(x), 0) for x in (a, w, b))
    return bool(w and (a or b) and m["n"][w] < 3000 and not (a and lore.pair(a, w)) and not (b and lore.pair(w, b)))


def mend(text, looks, codec, w=(.6, 0., 9.), sure=(), real=True):
    """A line's text -> the text with words that are in no book replaced, where the ink bears the new word nearly as well.
    looks: the log-probabilities of every look; w: weight of the words, what a change must win by"""
    from .combine import ctc_scores
    ids, W, done = lore.load()["ids"], text.split(), []
    for i in range(len(W)):
        if not lore.WORD.fullmatch(W[i]) or W[i] in sure:
            continue
        known = lore.fold(W[i]) in ids and len(W[i]) > 1
        if known and not (real and odd(W[i - 1] if i else "", W[i], W[i + 1] if i + 1 < len(W) else "")):
            continue
        C = near_words(W[i], W[i - 1] if i else "", W[i + 1] if i + 1 < len(W) else "", far=not known, most=6 if known else 14)
        if i + 1 < len(W) and lore.fold(W[i] + W[i + 1]) in ids:
            C.append(W[i] + W[i + 1] + "\0")                          # one word broken in two
        if not C:
            continue
        T = [text] + [" ".join(W[:i] + [c.rstrip("\0")] + W[i + (2 if c.endswith("\0") else 1):]) for c in C]
        ink = np.mean([ctc_scores(lp, T, codec) for lp in looks], 0)
        near = " ".join(W[max(0, i - 1):i]), " ".join(W[i + 1:i + 2])
        said = np.array([lore.score(" ".join([near[0], x.rstrip("\0"), "" if x.endswith("\0") else near[1]])) for x in [W[i]] + C])
        got = ink + w[0] * said
        j = int(np.argmax(got))
        if j and got[j] - got[0] > w[2 if known else 1]:
            done.append((W[i], C[j - 1].rstrip("\0")))
            if C[j - 1].endswith("\0"):
                W[i], W[i + 1] = "", W[i] + W[i + 1]
            else:
                W[i] = C[j - 1]
            W2 = [x for x in W if x]
            text = " ".join(W2)
    return " ".join(x for x in W if x), done


def choose(L, w):
    return max(range(len(L)), key=lambda i: sum(a * b for a, b in zip(L[i][4], w)))


def weights():
    return json.loads(WEIGHTS.read_text())["weights"]


class Reading(list):
    """[(text, confidence, chars)] that also knows which words were mended: changes[i] = [(as read, as mended)]"""
    changes = ()


def fit(ch, old, new):
    """The places of the letters after some words changed. ch: [letter, from, to, how sure] in the order they lie on the page"""
    from .text import visual
    if old == new:
        return ch
    out, O, N = [], "".join(c[0] for c in ch), visual(new)
    for op, a, b, c, d in SequenceMatcher(None, O, N, autojunk=False).get_opcodes():
        if op == "equal":
            out += [list(x) for x in ch[a:b]]
        elif d > c:                                                  # the new letters share the room of the old ones
            x0 = ch[a][1] if a < b else ch[a - 1][2] if a else ch[0][1] if ch else 0
            x1 = ch[b - 1][2] if a < b else ch[a][1] if a < len(ch) else x0
            step, sure = max(0, x1 - x0) / (d - c), min([x[3] for x in ch[a:b]] or [.5])
            out += [[N[c + i], x0 + i * step, max(x0 + i * step, x0 + (i + 1) * step - 1), sure] for i in range(d - c)]
    return out


def read(crops, bs=16, changes=None, rec=None):
    """Like Recognizer.read. changes: a list that gets [(as read, as mended)] for every line; rec: places are given in this reader's steps"""
    out = Reading()
    out.changes = []
    if not crops:
        return out
    w, R = weights(), readers()
    for a in range(0, len(crops), 24):                               # a page of many lines does not hold all its looks at once
        quiet.hold()
        looks = []
        for i, L in enumerate(proposals(R, crops[a:a + 24], bs, looks)):
            t, c, ch, by = L[choose(L, w)][:4]
            new, did = mend(t, [p[i] for p in looks], R["large"].codec) if lore.ready() and t else (t, [])
            ch = fit(ch, t, new)
            if rec is not None:
                k = rec.steps(crops[a + i]) / R[by].steps(crops[a + i])
                ch = [[x, p * k, (q + 1) * k - 1, s] for x, p, q, s in ch]
            out.append((new, c, ch))
            out.changes.append(did)
    if changes is not None:
        changes.extend(out.changes)
    return out


def tune(n=900):
    from .careful import lines
    from .text import distance, skeleton
    rows, ims = lines(0, n)
    R, t = readers(), time.time()
    P = [L for i in range(0, len(ims), 60) for L in proposals(R, ims[i:i + 60], 24)]
    took = time.time() - t
    E = [np.array([distance(skeleton(x[0]), skeleton(r["t"])) for x in L]) for L, r in zip(P, rows)]
    S = [np.array([x[4] for x in L]) for L in P]
    N = [len(skeleton(r["t"])) for r in rows]
    pages = sorted({r["page"] for r in rows})
    half = set(pages[::2])
    A, B = ([i for i, r in enumerate(rows) if (r["page"] in half) == on] for on in (True, False))
    rate = lambda ix, w: 100 * sum(E[i][int(np.argmax(S[i] @ np.array(w)))] for i in ix) / sum(N[i] for i in ix)
    first = lambda ix, name: 100 * sum(next((E[i][j] for j, x in enumerate(P[i]) if x[3] == name), E[i][0]) for i in ix) / sum(N[i] for i in ix)
    grid = [(a, b, c, d) for a in (1.,) for b in (0, .15, .3, .5, .75, 1) for c in (0, .1, .2, .35, .5, .75, 1) for d in (0, .5, 1, 2, 3, 4)]
    w = min(grid, key=lambda w: rate(A, w))
    out = dict(weights=w, lines=len(rows), seconds=round(took), tuned_half=round(rate(A, w), 2), other_half=round(rate(B, w), 2),
               large_alone=round(first(B, "large"), 2), best_possible=round(100 * sum(E[i].min() for i in B) / sum(N[i] for i in B), 2))
    print(json.dumps(out))
    WEIGHTS.write_text(json.dumps(out))


class Both:
    """For the exam, which only wants something that reads."""
    name = "together"

    def read(self, crops, bs=16):
        return read(crops, bs)


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        tune()
    else:
        from .exam import passages, summary
        t = time.time()
        print(summary(passages(Both(), "test")), round(time.time() - t), "s")

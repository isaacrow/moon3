"""Remembers every edit and points it out where the same thing was read again.

An edit is kept with what the computer had read, so "this was read so, and it is really so" can be looked for on every
other page. Words read as one (or one word read as two) count as edits too. Nothing is changed by itself: a suggestion
waits until the person takes it or says "not here".
"""
import json
import re
import sqlite3
import threading
import time

import numpy as np

from . import ROOT, common, index, library, teach
from .text import clean, distance, skeleton

EDITS, NO = ROOT / "data/edits.jsonl", ROOT / "data/suggestions_no.jsonl"
FRONT = ("وال", "بال", "فال", "كال", "لل", "ال", "و", "ف", "ب", "ك", "ل")       # what Arabic writes onto the front of a word
_c, lock = {}, threading.RLock()


def _rows(f):
    return [json.loads(l) for l in open(f, encoding="utf-8")] if f.exists() else []


def _add(f, **r):
    with lock:
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as h:
            h.write(json.dumps(dict(r, when=int(time.time())), ensure_ascii=False) + "\n")
        _c.pop("mark", None)


def note(page, line, read, was, now, via="line", part=False):
    """Every edit made anywhere passes through here. An empty `now` is a correction taken back."""
    _add(EDITS, page=page, line=line, read=read, was=was, now=clean(now), via=via, part=part)


def refuse(was, now, page=None, line=None):
    """Not here (one place), or never again (no page)."""
    _add(NO, was=was, now=now, page=page, line=line)


# ---------------------------------------------------------------- which words became which
def pairs(a, b):
    """Two versions of one line as word lists -> [(i0, i1, j0, j1)]: words i0..i1 of a are words j0..j1 of b."""
    s = 0
    while s < min(len(a), len(b)) and a[s] == b[s]:
        s += 1
    e = 0
    while e < min(len(a), len(b)) - s and a[-1 - e] == b[-1 - e]:
        e += 1
    A, B = a[s:len(a) - e], b[s:len(b) - e]
    K = lambda W: "".join(skeleton(w) or w for w in W)
    best = {(0, 0): (0, None)}
    for i in range(len(A) + 1):
        for j in range(len(B) + 1):
            if (i, j) not in best:
                continue
            c0 = best[i, j][0]
            for x, y in ((1, 1), (1, 2), (2, 1), (1, 3), (3, 1), (1, 0), (0, 1)):
                if i + x > len(A) or j + y > len(B):
                    continue
                if not x or not y:
                    c = .75
                else:
                    p, q = K(A[i:i + x]), K(B[j:j + y])
                    c = distance(p, q) / max(len(p), len(q), 1) * max(x, y) + .02 * (x + y - 2) + (.01 if A[i:i + x] != B[j:j + y] else 0)
                if c0 + c < best.get((i + x, j + y), (9e9,))[0]:
                    best[i + x, j + y] = (c0 + c, (i, j))
    mid, at = [], (len(A), len(B))
    while at != (0, 0):
        p = best[at][1]
        mid.append((p[0] + s, at[0] + s, p[1] + s, at[1] + s))
        at = p
    return [(k, k + 1, k, k + 1) for k in range(s)] + mid[::-1] + [(len(a) - e + k, len(a) - e + k + 1, len(b) - e + k, len(b) - e + k + 1) for k in range(e)]


def placed(chars, text, fixed=None):
    """The words of a line as they stand now, with their place on it -> [[word, x0, x1, certainty, first, last raw word, edited]]"""
    S = teach.spans(chars)
    if [s[0] for s in S] != text.split():                            # a reading without letter places
        n = max(1, len(text.split()))
        S = [(w, 1 - (i + 1) / n, 1 - i / n, .5) for i, w in enumerate(text.split())]
    if not fixed:
        return [[t, a, b, p, i, i + 1, False] for i, (t, a, b, p) in enumerate(S)]
    raw, now, out = [s[0] for s in S], fixed.split(), []
    for i0, i1, j0, j1 in pairs(raw, now):
        if j0 == j1:
            continue
        new = raw[i0:i1] != now[j0:j1]
        if i0 == i1:                                                # a word the reader missed: between its neighbours
            x = S[i0 - 1][1] if i0 else 1.
            y = S[i0][2] if i0 < len(S) else 0.
            a, b, p = min(x, y), max(x, y), 1.
        else:
            a, b = min(s[1] for s in S[i0:i1]), max(s[2] for s in S[i0:i1])
            p = 1. if new else min(s[3] for s in S[i0:i1])
        L, right = [max(1, len(w)) for w in now[j0:j1]], b
        for w, n in zip(now[j0:j1], L):
            left = right - (b - a) * n / sum(L)
            out.append([w, round(left, 4), round(right, 4), p, i0, i1, new])
            right = left
    return out


def finished(W, sure=()):
    """Nothing doubtful is left, so the whole line can be a lesson."""
    known = common.table().get("one") or {}
    return len(W) >= 2 and all(w[6] or i in sure or w[3] >= .7 and (len(skeleton(w[0])) <= 3 or skeleton(w[0]) in known) for i, w in enumerate(W))


# ---------------------------------------------------------------- what the edits teach
def kind(was, now):
    a, b = was.split(), now.split()
    return "split" if len(b) > len(a) else "join" if len(b) < len(a) else "word"


def rules():
    """-> {letters of the words as read: {right words: rule}}"""
    m = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in (EDITS, NO, library.CJ))
    with lock:
        if _c.get("mark") == m:
            return _c["rules"]
        first = {}
        for r in _rows(EDITS):
            if r["read"]:
                first.setdefault((r["page"], r["line"]), r["read"])
        out, db = {}, None
        for (page, line), now in library.corrections().items():
            read = first.get((page, line))
            if read is None:                                        # corrected before edits were remembered
                db = db or sqlite3.connect(index.DB, timeout=30)
                read = (db.execute("select text from line where page=? and n=?", (page, line)).fetchone() or [""])[0]
            a, b = read.split(), now.split()
            for i0, i1, j0, j1 in pairs(a, b):
                x, y = " ".join(a[i0:i1]), " ".join(b[j0:j1])
                k = tuple(skeleton(w) for w in a[i0:i1])
                if not x or not y or x == y or len("".join(k)) < 2:
                    continue
                if distance("".join(k), skeleton(y)) > .67 * max(len("".join(k)), len(skeleton(y))):
                    continue                                        # a rewritten line says nothing about how words are misread
                r = out.setdefault(k, {}).setdefault(y, dict(was=x, now=y, n=0, no=0, hands=set(), at=[], kind=kind(x, y)))
                r["n"] += 1
                r["hands"].add(teach.group(page)[0])
                r["at"].append([page, line])
        here = set()
        for r in _rows(NO):
            k = tuple(skeleton(w) for w in r["was"].split())
            if r["page"]:
                here.add((r["page"], r["line"], k, r["now"]))
            R = out.get(k, {}).get(r["now"])
            if R:
                R["no"] += 1 if r["page"] else 1000
        _c.update(mark=m, rules=out, here=here)
        _c.pop("places", None)
        return out


def _live(r):
    return r["no"] < 3 or r["no"] < r["n"]


def _chain(W):
    """How usual a run of words is in the typed books."""
    t = common.table()
    if not t:
        return 0.
    V, s = len(t["one"]), 0.
    for p, o in zip(W, W[1:]):
        u = (t["one"].get(o, 0) + .05) / t["all"]
        s += np.log((int(t["two"][int(common.pair(common.code(p), common.code(o)))]) + 60 * u) / (t["one"].get(p, 0) + 60)) if p else np.log(u)
    return float(s)


def _find(R, key):
    """Rules for these words: the same words, or the same behind another "and", "the", "with"."""
    if key in R:
        yield "", R[key]
    for f in FRONT:
        if len(key[0]) - len(f) >= 3 and key[0].startswith(f):
            k = (key[0][len(f):],) + key[1:]
            if k in R:
                yield f, R[k]


def facts(K, W, i, n, to, r, front, same, known):
    """What tells a repeated misreading from a word that is right this time."""
    key, f = K[i:i + n], lambda w: float(np.log1p(known.get(w, 0)))
    side = lambda M: _chain([K[i - 1] if i else ""] + M + ([K[i + n]] if i + n < len(K) else []))
    sure, a, b = min(w[3] for w in W[i:i + n]), "".join(key), "".join(to)
    return [min(map(f, key)), min(map(f, to)), float(not all(k in known for k in key)), float(all(k in known for k in to)),
            max(-15., min(15., side(to) - side(key))), sure, float(sure < .6), float(same), float(np.log(r["n"])), float(n > len(to)), float(n < len(to)),
            float(bool(front)), distance(a, b) / max(len(a), len(b), 1), float(min(len(a), 8)), float(len(r["hands"]) > 1)]


# learned from 10,700 lines whose true text is known from a typed book
WEIGHTS = [-.379, .188, -.192, .984, .064, -1.969, -.268, 1.325, .85, .689, -.962, -1.47, -4.497, .045, .058]
BIAS, CUT = .253, .45                                              # measured: 65-70% of such suggestions are right, a quarter of the repeats are caught


def worth(f):
    return float(1 / (1 + np.exp(-(BIAS + sum(w * x for w, x in zip(WEIGHTS, f)))))) if WEIGHTS else 1.


def suggest(page, line, W):
    """W from placed() -> suggestions for this line, the best one per place"""
    R = rules()
    if not R:
        return []
    known, hand = common.table().get("one") or {}, teach.group(page)[0]
    K, out = [skeleton(w[0]) for w in W], []
    for n in (3, 2, 1):
        for i in range(len(W) - n + 1):
            key = tuple(K[i:i + n])
            if any(not k for k in key) or any(o["i"] < i + n and i < o["j"] for o in out) or any(w[6] for w in W[i:i + n]):
                continue
            best = None
            for front, found in _find(R, key):
                for r in found.values():
                    was, now = " ".join(w[0] for w in W[i:i + n]), front + r["now"]
                    if was == now or not _live(r) or (page, line, key, now) in _c["here"] or [page, line] in r["at"] and not front:
                        continue
                    same = hand in r["hands"]
                    to = [skeleton(w) for w in now.split()]
                    f = facts(K, W, i, n, to, r, front, same, known)
                    good = CUT if "".join(to) == "".join(key) and len(to) == n and same else worth(f)
                    if good >= CUT and (best is None or good > best["good"]):
                        best = dict(i=i, j=i + n, was=was, now=now, n=r["n"], kind=r["kind"], rule=r["now"], same=same, good=round(good, 2), frm=r["at"][-1])
            if best:
                out.append(best)
    return sorted(out, key=lambda o: o["i"])


# ---------------------------------------------------------------- the same thing on every other page
def places(limit=300):
    """Every place in the collection where something you corrected was read again."""
    R = rules()
    with lock:
        if "places" in _c and time.time() - _c["places_at"] < 600:
            return _c["places"]
    said = sorted({r["was"] for F in R.values() for r in F.values() if _live(r)}, key=len, reverse=True)
    out = []
    if said:
        look = re.compile("(?:^| )(?:%s)?(?:%s)(?= |$)" % ("|".join(FRONT), "|".join(map(re.escape, said))))
        hits = [l for l in library.corpus()["lines"] if look.search(l[2])][:4000]
        db, fix = sqlite3.connect(index.DB, timeout=30), library.corrections()
        for page, line, _, conf in hits:
            t, ch = db.execute("select text,chars from line where page=? and n=?", (page, line)).fetchone() or ("", "[]")
            W = placed(json.loads(ch), t, fix.get((page, line)))
            out += [dict(s, page=page, line=line, words=[w[0] for w in W], x0=min(w[1] for w in W[s["i"]:s["j"]]), x1=max(w[2] for w in W[s["i"]:s["j"]])) for s in suggest(page, line, W)]
    out = sorted(out, key=lambda o: (-o["same"], -o["good"]))
    with lock:
        _c.update(places=out, places_at=time.time())
    return out


def learned():
    """The list on the Teach screen."""
    n = {}
    for p in places():
        k = p["rule"]
        n[k] = n.get(k, 0) + 1
    out = [dict(was=r["was"], now=r["now"], n=r["n"], kind=r["kind"], places=n.get(r["now"], 0), at=r["at"][-1]) for F in rules().values() for r in F.values() if r["no"] < 1000]
    return sorted(out, key=lambda r: (-r["places"], -r["n"]))

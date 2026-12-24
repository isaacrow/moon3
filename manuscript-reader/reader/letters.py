"""Gathers the letters of all pages under one another, and puts the ones the reader could not make out in groups of their own.

python -m reader.letters        about a minute; writes data/letters.json
"""
import io
import json
import sqlite3
import sys
import time

import numpy as np
from PIL import Image

from . import ROOT, index
from .harvest import PAGES
from .teach import AFTER, STOPS

OUT = ROOT / "data/letters.json"


def cuts(ch):
    """Every letter of a line with its form and the place it takes up -> dicts; w is the word, k the letter in it"""
    out, w, k = [], 0, 0
    for i, (c, a, b, p) in enumerate(ch):
        if c == " ":
            w, k = w + (k > 0), 0
            continue
        if c in AFTER:
            prev, nxt = (ch[i - 1] if i else None), (ch[i + 1] if i + 1 < len(ch) else None)
            before = bool(prev and prev[0] in AFTER and prev[0] not in STOPS)
            after = bool(nxt and nxt[0] in AFTER and c not in STOPS)
            mid = (a + b) / 2
            right = (prev[1] + prev[2]) / 2 if prev else min(1, mid + .03)
            left = (nxt[1] + nxt[2]) / 2 if nxt else max(0, mid - .03)
            x0, x1 = mid - min(.03, abs(mid - left) * .62), mid + min(.03, abs(right - mid) * .62)
            if x1 - x0 > .003:
                out.append(dict(c=c, p=p, x0=round(x0, 4), x1=round(x1, 4), w=w, k=k, form="middle" if before and after else "end" if before else "start" if after else "alone",
                                near=min([q[3] for q in (prev, nxt) if q] or [0])))
        k += 1
    return out


def look(im, x0, x1, n=32):
    """The shape of a letter as numbers: where its strokes run and which way they lean."""
    w, h = im.size
    c = (x0 + x1) / 2 * w
    r = h * .34
    a = 1 - np.asarray(im.crop((round(c - r), 0, round(c + r), h)).resize((n, round(n * 1.5)), Image.BILINEAR), np.float32) / 255
    a = np.clip(a - np.median(a), 0, None)
    a /= a.max() + 1e-3
    a *= np.exp(-((np.arange(n) - (n - 1) / 2) / (n * .32)) ** 2)[None]
    gy, gx = np.gradient(a)
    m, t = np.hypot(gx, gy), (np.arctan2(gy, gx) / np.pi * 4).astype(int) % 4
    f = [((m * (t == o)).reshape(12, 4, 8, 4).sum((1, 3))).ravel() for o in range(4)] + [a.reshape(12, 4, 8, 4).mean((1, 3)).ravel() * 3]
    v = np.sqrt(np.concatenate(f))
    return v / (np.linalg.norm(v) + 1e-6)


SAID = ROOT / "data/letters_said.jsonl"
_c = {}


def said():
    """What the person answered -> {(page, line, word, letter): right letter, or "" for no letter at all}"""
    out = {}
    if SAID.exists():
        for l in open(SAID, encoding="utf-8"):
            r = json.loads(l)
            out[r["page"], r["n"], r["w"], r["k"]] = r["to"]
    return out


def say(page, n, w, k, was, to):
    with open(SAID, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(page=page, n=n, w=w, k=k, was=was, to=to, when=int(time.time())), ensure_ascii=False) + "\n")


def item(page, n, W, c):
    a, b = W[c["w"]][1], W[c["w"]][2]
    return dict(page=page, n=n, w=c["w"], k=c["k"], c=c["c"], p=c["p"], form=c["form"], x0=c["x0"], x1=c["x1"], a=round(min(a, c["x0"]), 4), b=round(max(b, c["x1"]), 4), word=W[c["w"]][0])


def alternatives(rec, im, ch, W, c, n=4, trust=.2):
    """What the reader hesitates between, and what makes a usual word -> letters, its own reading first.
    Measured on 1,100 doubtful letters with known text: its own is right 66% of the time, one of the four 95%."""
    from . import common
    from .text import skeleton
    if "at" not in _c:
        t = {k: v[0] for k, v in rec.codec.c2l.items() if len(v) == 1 and k in AFTER}
        _c.update(at=list(t.values()), ab=list(t))
    lp = np.asarray(rec.log_probs([im])[0])
    x = [q for q in ch if q[0] != " "][sum(len(v[0]) for v in W[:c["w"]]) + c["k"]]
    s = [int((v * im.width + 16) / (im.width + 32) * len(lp)) for v in (x[1], x[2])]
    o, words = W[c["w"]][0], [v[0] for v in W]
    P = lp[max(0, s[0] - 1):s[1] + 2].max(0)[_c["at"]] + trust * np.array(common.likely(words, c["w"], [skeleton(o[:c["k"]] + z + o[c["k"] + 1:]) for z in _c["ab"]]))
    return [c["c"]] + [_c["ab"][i] for i in np.argsort(-P)[:n + 1] if _c["ab"][i] != c["c"]][:n - 1]


def gather(each=24, unknown=1500, minutes=4):
    import random
    import torch
    from .catalog import records
    from .core import BEST_MODEL, open_reader
    from .teach import spans
    from .text import skeleton
    torch.set_num_threads(3)
    from .harvest import key_of
    t, db = time.time(), sqlite3.connect(index.DB, timeout=30)
    ok = {key_of(r, i) for r in records() if r["split"] == "train" for i in range(len(r["files"]))}      # pages kept back for testing stay out
    pages = [p for p, in db.execute("select page from page") if p in ok or p.startswith("up_")]
    random.Random(int(t)).shuffle(pages)
    known, count, doubt = {}, {}, []
    for i, p in enumerate(pages):
        if time.time() - t > 40:
            break
        here = {}
        for n, conf, chars in db.execute("select n,conf,chars from line where page=? and conf>.8 and length(text)>12", (p,)):
            ch = json.loads(chars)
            W, L = spans(ch), cuts(ch)
            low = sum(1 for q in ch if q[0] != " " and q[3] < .7)
            for c in L:
                count[c["c"]] = count.get(c["c"], 0) + 1
                if c["p"] >= .97 and c["near"] >= .9:
                    v = known.setdefault(c["c"], {}).setdefault(c["form"], [])
                    if len(v) < each and here.get((c["c"], c["form"]), 0) < 1:
                        here[c["c"], c["form"]] = 1
                        v.append(item(p, n, W, c))
                elif c["p"] < .6 and c["near"] > .8 and len(W[c["w"]][0]) > 1:
                    doubt.append((low > 1, random.random(), p, n, c["w"], c["k"]))
    print("pages", i + 1, "letters", sum(count.values()), "doubtful", len(doubt), f"{time.time() - t:.0f}s", flush=True)
    doubt.sort()                                                     # first those that finish their line with one tap
    rec, out, per = open_reader(BEST_MODEL, "cpu"), [], {}
    done, twins = said(), 0
    for more, _, p, n, w, k in doubt:
        if len(out) >= unknown or time.time() - t > minutes * 60:
            break
        if per.get(p, 0) >= 3 or (p, n, w, k) in done:
            continue
        per[p] = per.get(p, 0) + 1
        ch = json.loads(db.execute("select chars from line where page=? and n=?", (p, n)).fetchone()[0])
        l = json.loads((PAGES / f"{p}.json").read_text(encoding="utf-8"))["lines"][n]
        with open(PAGES / f"{p}.bin", "rb") as f:
            f.seek(l["o"])
            im = Image.open(io.BytesIO(f.read(l["s"]))).convert("L")
        W = spans(ch)
        c = next(c for c in cuts(ch) if (c["w"], c["k"]) == (w, k))
        x = dict(item(p, n, W, c), could=alternatives(rec, im, ch, W, c), alone=not more)
        if skeleton(x["could"][0]) == skeleton(x["could"][1]):       # with or without hamza: scribes rarely write it, so it teaches little
            twins += 1
            if twins > unknown // 12:
                continue
        out.append(x)
    f = OUT.with_suffix(".part")
    f.write_text(json.dumps(dict(when=int(time.time()), known=known, count=count, unknown=out, pages=i + 1), ensure_ascii=False), encoding="utf-8")
    f.replace(OUT)
    print("unknown", len(out), f"{time.time() - t:.0f}s ### ALL DONE")


def load_():
    m = OUT.stat().st_mtime if OUT.exists() else 0
    if _c.get("m") != m:
        _c.update(m=m, d=json.loads(OUT.read_text(encoding="utf-8")) if m else dict(when=0, known={}, count={}, unknown=[], pages=0))
    return _c["d"]


def pair_of(x):
    return "".join(sorted(x["could"][:2]))


def alphabet():
    """All letters with how often they came, and the unknown ones grouped by what they could be."""
    d, s, g = load_(), said(), {}
    left = [x for x in d["unknown"] if (x["page"], x["n"], x["w"], x["k"]) not in s]
    for x in left:
        g.setdefault(pair_of(x), []).append(x)
    G = sorted(g.items(), key=lambda v: -len(v[1]))
    mine = {}
    for c in s.values():
        mine[c] = mine.get(c, 0) + 1
    return dict(when=d["when"], pages=d["pages"], unknown=len(left), said=len(s),
                letters=[dict(c=c, n=n, mine=mine.get(c, 0), one=next((v[0] for v in d["known"].get(c, {}).values() if v), None)) for c, n in d["count"].items()],
                groups=[dict(id=k, n=len(v), some=v[:4]) for k, v in G])


def under(c):
    """The shapes gathered under one letter, those the person put there first."""
    d, s = load_(), said()
    every = {(x["page"], x["n"], x["w"], x["k"]): x for x in d["unknown"] + [x for F in d["known"].values() for v in F.values() for x in v]}
    out = [dict(every[k], mine=True) for k, to in s.items() if to == c and k in every]
    return out[::-1] + [x for v in d["known"].get(c, {}).values() for x in v if (x["page"], x["n"], x["w"], x["k"]) not in s]


def group(g):
    s = said()
    return [x for x in load_()["unknown"] if pair_of(x) == g and (x["page"], x["n"], x["w"], x["k"]) not in s]


if __name__ == "__main__":
    gather()

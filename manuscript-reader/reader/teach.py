"""Ways to teach the reader without typing every line: paste a text you already have, tap the right word, see how
a scribe forms each letter, show it a line it missed, and give one manuscript lessons of its own.

python -m reader.teach hand <page>     lessons for one manuscript, from its corrected and matched lines
"""
from . import ROOT
import io
import json
import math
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

from . import index, library
from .align import locate
from .harvest import PAGES, page_crops
from .pack import PACK, small
from .text import MARKS, clean, distance, skeleton, visual

HANDS = ROOT / "models/hands"
_c = {}


# ---------------------------------------------------------------- "I already have this text"
def _letters(words):
    s, own = [], []
    for i, w in enumerate(words):
        for x in skeleton(w):
            s.append(x)
            own.append(i)
    return "".join(s), own


def place(text, lines, worst=.42):
    """Which words of a known text stand on which line. lines: [(number, reading)] in reading order.
    -> [(number, first word, end word, share of letters that differ)]; the order of the text must follow the lines."""
    words = clean(text).split()
    hay, own = _letters(words)
    found = []
    for n, t in lines:
        k = skeleton(t)
        if len(k) < 7 or not hay:
            continue
        cost, where = locate(k, hay)
        hit = [w for w in where if w is not None]
        if cost / len(k) <= min(worst, .2 + len(k) / 100) and hit:
            found.append((n, own[hit[0]], own[hit[-1]] + 1, cost / len(k)))
    # the longest run of lines whose words come one after another
    best = []
    for i, f in enumerate(found):
        s = (1 - f[3]) * (f[2] - f[1])
        j = max((j for j in range(i) if found[j][1] < f[1] and found[j][2] <= f[2]), key=lambda j: best[j][0], default=None)
        best.append((s + (best[j][0] if j is not None else 0), j))
    out, i = [], max(range(len(best)), key=lambda i: best[i][0], default=None)
    while i is not None:
        out.append(list(found[i]))
        i = best[i][1]
    out.reverse()
    for a, b in zip(out, out[1:]):                                   # a word cannot stand on two lines
        if b[1] < a[2]:
            b[1] = a[2]
    out = [o for o in out if o[2] > o[1]]
    # one unread line between two placed ones takes the words left between them
    num, at = [n for n, _ in lines], {o[0]: o for o in out}
    for a, b in zip(out[:], out[1:]):
        i, j = num.index(a[0]), num.index(b[0])
        if j - i == 2 and 2 <= b[1] - a[2] <= 25:
            at[num[i + 1]] = [num[i + 1], a[2], b[1], 1.]
    return words, [at[n] for n in num if n in at]


def propose(rec, key, text, lines, ims):
    """Line by line what the pasted text says, with line ends settled against the picture."""
    from .edges import settle
    words, got = place(text, lines)
    if not got:
        return []
    items = []
    for i, (n, a, b, e) in enumerate(got):
        lo, hi = got[i - 1][2] if i else 0, got[i + 1][1] if i + 1 < len(got) else len(words)
        items.append((words[max(lo, a - 4):a], words[a:b], words[b:min(hi, b + 4)]))
    fixed = settle(rec, [ims[g[0]] for g in got], items) if rec else [(x[1], 0, 0) for x in items]
    read, out = dict(lines), []
    for (n, _, _, e), (w, _, _) in zip(got, fixed):
        s = " ".join(w)
        d = distance(skeleton(s), skeleton(read[n])) / max(1, len(skeleton(s)))
        out.append(dict(n=n, text=s, read=read[n], differ=round(min(1, d), 3), sure=d <= .3))
    return out


# ---------------------------------------------------------------- one doubtful word
def vocabulary():
    """Known words by length: those the typed books use at least three times, and those of your own library."""
    if "words" not in _c:
        from .common import table
        f = ROOT / "data/words.json"
        W, by, spelt = json.loads(f.read_text(encoding="utf-8")) if f.exists() else [], {}, {}
        for x in W:
            if "\u0600" < x[0] < "\u06ff":
                spelt.setdefault(skeleton(x), x)
        one = table().get("one") or {}
        spelt.update(table().get("spelt") or {})
        for w in one or spelt:
            spelt.setdefault(w, w)
            if 2 <= len(w) <= 14 and "\u0600" < w[0] < "\u06ff":
                by.setdefault(len(w), []).append(w)
        import bisect
        L = sorted(one or spelt)
        _c["starts"] = lambda k: L[bisect.bisect_left(L, k):bisect.bisect_left(L, k + "\uffff")]
        _c["spelt"] = spelt
        _c["words"] = {n: (L, np.array([[ord(c) for c in w] for w in L], np.int32)) for n, L in by.items()}
    return _c["words"]


def near(word, limit=400):
    """Known words that look like this one: the same length with up to two other letters, or one letter more or less."""
    k, V, out = skeleton(word), vocabulary(), {}
    if not k:
        return []
    a = np.array([ord(c) for c in k], np.int32)
    if len(k) in V:
        L, M = V[len(k)]
        d = (M != a).sum(1)
        for i in np.flatnonzero(d <= (1 if len(k) < 4 else 2 if len(k) < 8 else 3)):
            out[L[i]] = int(d[i])
    if len(k) > 2:
        for drop in range(len(k)):                                    # the reader saw a letter too many
            w = k[:drop] + k[drop + 1:]
            if len(w) in V and (V[len(w)][1] == np.delete(a, drop)).all(1).any():
                out.setdefault(w, 1)
        if len(k) + 1 in V:                                           # or missed one
            L, M = V[len(k) + 1]
            for p in range(len(k) + 1):
                for i in np.flatnonzero((np.delete(M, p, 1) == a).all(1)):
                    out.setdefault(L[i], 1)
    if len(k) > 2:                                                    # the end of the word may be cut off or misread
        from .common import table
        one = table().get("one") or {}
        more = [w for w in _c["starts"](k[:-1] if len(k) > 3 else k) if len(w) - len(k) in (1, 2, 3)]
        for w in sorted(more, key=lambda w: -one.get(w, 0))[:60]:
            out.setdefault(w, 2)
    return sorted(out, key=out.get)[:limit]


def choices(rec, im, text, i, n=4, trust=.4):
    """The likeliest readings of word i, scored on the picture together with the rest of the line -> [(word, share)]"""
    import torch
    from .train import target
    vocabulary()
    w = text.split()
    opts = [w[i]] + [o for o in dict.fromkeys(_c["spelt"].get(x, x) for x in near(w[i])) if o != w[i]]
    lp = rec.log_probs([im])[0]
    c2l = {k: v[0] for k, v in rec.codec.c2l.items() if len(v) == 1}
    Y = [[c2l[c] for c in visual(target(" ".join(w[:i] + [o] + w[i + 1:]))) if c in c2l] for o in opts]
    y = torch.tensor([c for s in Y for c in s])
    cost = torch.nn.functional.ctc_loss(lp[:, None].expand(-1, len(Y), -1), y, torch.full((len(Y),), len(lp)), torch.tensor([len(s) for s in Y]), reduction="none").numpy()
    cost = np.where(np.isfinite(cost) & (cost > 0), cost, 1e4)
    from .common import likely
    s = -cost + trust * np.array(likely(w, i, [skeleton(o) for o in opts]))       # looks right, and fits its neighbours
    p = np.exp(s - s.max())
    p /= p.sum()
    out, seen = [], set()
    for j in np.argsort(-p):
        if skeleton(opts[j]) not in seen:
            seen.add(skeleton(opts[j]))
            out.append((opts[j], round(float(p[j]), 3)))
        if len(out) == n:
            break
    return out


def spans(chars):
    """Words of a reading with their place on the line and the least certain letter -> [(text, x0, x1, certainty)]"""
    out, cur = [], []
    for c in chars + [[" ", 0, 0, 1]]:
        if c[0] == " ":
            if cur:
                out.append(("".join(x[0] for x in cur), min(x[1] for x in cur), max(x[2] for x in cur), min(x[3] for x in cur)))
            cur = []
        else:
            cur.append(c)
    return out


def one_word_short(cat, limit=300, fresh=False):
    """Lines read well except for one word: one tap finishes them. At most two per page, less certain scripts first."""
    m = index.DB.stat().st_mtime if index.DB.exists() else 0
    kept = ROOT / "cache/short.json"
    if "short" not in _c and kept.exists():                          # yesterday's list will do until the new one is ready
        d = json.loads(kept.read_text(encoding="utf-8"))
        _c.update(short=[tuple(x) for x in d["short"]], short_at=d["at"])
    if _c.get("short_at") != m and (fresh or "short" not in _c):
        vocabulary()
        out = []
        for p, n, t, ch in sqlite3.connect(index.DB).execute("select page,n,text,chars from line where conf>.86 and length(text) between 20 and 90"):
            if p not in cat or cat[p]["split"] != "train":
                continue
            W = spans(json.loads(ch))
            bad = [i for i, w in enumerate(W) if w[3] < .7 or (len(skeleton(w[0])) > 3 and skeleton(w[0]) not in _c["spelt"])]
            if len(bad) == 1 and len(W) >= 4 and 0 < bad[0] < len(W) - 1 and len(skeleton(W[bad[0]][0])) >= 3 and min(w[3] for i, w in enumerate(W) if i != bad[0]) > .8:
                out.append((p, n, " ".join(w[0] for w in W), bad[0], W[bad[0]][1], W[bad[0]][2]))
        import random
        random.Random(7).shuffle(out)
        out.sort(key=lambda x: cat[x[0]]["script"] not in ("nastaliq", "ruqah"))
        _c.update(short=out, short_at=m)
        kept.parent.mkdir(exist_ok=True)
        kept.write_text(json.dumps(dict(at=m, short=out), ensure_ascii=False), encoding="utf-8")
    done = set(library.corrections()) | {tuple(x) for x in (json.loads(library.SKIP.read_text()) if library.SKIP.exists() else [])}
    used, res = {}, []
    for x in _c["short"]:
        if (x[0], x[1]) not in done and used.get(x[0], 0) < 2:
            used[x[0]] = used.get(x[0], 0) + 1
            res.append(x)
            if len(res) >= limit:
                break
    return res


# ---------------------------------------------------------------- how this scribe writes each letter
AFTER = set("ابتثجحخدذرزسشصضطظعغفقكلمنهويىئةؤأإآپچژگکی")
STOPS = set("ادذرزوأإآؤةىءژ")                                         # these never join the letter that follows


def forms(key, each=10):
    """Every letter on the page, cut where its neighbours begin -> {letter: {form: [[line, x0, x1, certainty]]}}"""
    out = {}
    for n, ch in sqlite3.connect(index.DB).execute("select n,chars from line where page=? order by n", (key,)):
        C = json.loads(ch)
        for i, (c, a, b, p) in enumerate(C):
            if p < .8 or c not in AFTER:
                continue
            prev, nxt = (C[i - 1] if i else None), (C[i + 1] if i + 1 < len(C) else None)
            before = bool(prev and prev[0] in AFTER and prev[0] not in STOPS)
            after = bool(nxt and nxt[0] in AFTER and c not in STOPS)
            mid = (a + b) / 2
            right = (prev[1] + prev[2]) / 2 if prev else min(1, mid + .03)
            left = (nxt[1] + nxt[2]) / 2 if nxt else max(0, mid - .03)
            x0, x1 = mid - min(.03, abs(mid - left) * .62), mid + min(.03, abs(right - mid) * .62)
            if x1 - x0 > .003:
                f = "middle" if before and after else "end" if before else "start" if after else "alone"
                out.setdefault(c, {}).setdefault(f, []).append([n, round(x0, 4), round(x1, 4), p])
    for F in out.values():
        for f in F:
            F[f] = sorted(F[f], key=lambda v: -v[3])[:each]
    return out


# ---------------------------------------------------------------- lines the finder missed, or found by mistake
def write_page(key, d, blob):
    for ext, data in (("bin", blob), ("json", json.dumps(d).encode())):
        t = PAGES / f"{key}.{ext}.part"
        with open(t, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        t.replace(PAGES / f"{key}.{ext}")


def order(lines):
    """Added lines go after the nearest line above them; the rest keep their order."""
    out = [i for i, l in enumerate(lines) if not l.get("added")]
    y = lambda l: sum(p[1] for p in l["base"]) / len(l["base"])
    x = lambda l: (min(p[0] for p in l["base"]), max(p[0] for p in l["base"]))
    for i, l in enumerate(lines):
        if l.get("added"):
            a, b = x(l)
            up = [j for j in out if y(lines[j]) < y(l) and min(b, x(lines[j])[1]) - max(a, x(lines[j])[0]) > .3 * min(b - a, x(lines[j])[1] - x(lines[j])[0])]
            j = max(up, key=lambda j: y(lines[j]), default=None)
            out.insert(out.index(j) + 1 if j is not None else 0, i)
    return [i for i in out if not lines[i].get("hidden")]


def add_line(key, path, points, height=None):
    """points: along the foot of the writing, in page coordinates. -> number of the new line, its picture"""
    from kraken.containers import BaselineLine, Segmentation
    from .core import crop_lines, open_page
    d = json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8"))
    blob = (PAGES / f"{key}.bin").read_bytes()
    W, H = d["size"]
    P = sorted((min(W - 1, max(0, int(x))), min(H - 1, max(0, int(y)))) for x, y in points)
    if len(P) < 2 or P[-1][0] - P[0][0] < W * .01:
        raise ValueError("Draw along the whole line, from one end to the other.")
    if not height:
        tall = [max(p[1] for p in l["poly"]) - min(p[1] for p in l["poly"]) for l in d["lines"] if len(l["poly"]) > 2]
        height = float(np.median(tall)) if tall else H / 25
    height = min(max(12, height), H / 4)
    up, down = [(x, max(0, int(y - .72 * height))) for x, y in P], [(x, min(H - 1, int(y + .34 * height))) for x, y in P]
    poly = up + down[::-1]
    im = open_page(path)
    seg = Segmentation(type="baselines", imagename="", text_direction="horizontal-rl", script_detection=False, regions={}, line_orders=[],
                       lines=[BaselineLine(id="new", baseline=P, boundary=poly)])
    got = crop_lines(im, seg)
    if not got:
        raise ValueError("That line could not be cut out. Draw it again, a little longer.")
    j, w = small(got[0][0])
    d["lines"].append(dict(o=len(blob), s=len(j), w=w, cw=got[0][0].width, base=[list(p) for p in P], poly=[list(p) for p in poly], added=True))
    write_page(key, d, blob + j)
    return len(d["lines"]) - 1


def hide_line(key, n, hidden=True):
    d = json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8"))
    d["lines"][n]["hidden"] = bool(hidden)
    write_page(key, d, (PAGES / f"{key}.bin").read_bytes())


# ---------------------------------------------------------------- lessons for one manuscript
_leaves, _sure = {}, {}


def _books():
    """name -> its leaves, looked up again only when a file was added or removed"""
    d = ROOT / "data/uploads"
    at = d.stat().st_mtime_ns if d.exists() else 0
    if _leaves.get("at") != at:
        B = {}
        for f in d.glob("up_*_*.*") if at else ():
            if m := re.match(r"up_\d+_(.+)_\d{3}x*$", f.stem):
                B.setdefault(m[1], []).append(f.stem)
        _leaves.update(at=at, books={k: sorted(v) for k, v in B.items()})
    return _leaves["books"]


def group(key):
    """Pages of one manuscript: the leaves of one PDF belong together; every other picture stands alone."""
    m = re.match(r"up_\d+_(.+)_\d{3}x*$", key)
    if not m:
        return key, [key]
    return "doc_" + m[1], list(_books().get(m[1], [])) or [key]


def lessons(keys):
    """Everything known for certain on these pages: corrected lines, then lines matched closely to a typed book."""
    keys, out = set(keys), {}
    for name in ("matched", "corrections"):
        f = PACK / f"{name}.jsonl"
        if f.exists():
            s = f.stat()
            if _sure.get(name, (0,))[0] != (s.st_mtime_ns, s.st_size):       # 36,000 lines: read once, sorted by page
                P = {}
                for l in open(f, encoding="utf-8"):
                    r = json.loads(l)
                    P.setdefault(r["page"], []).append(r)
                _sure[name] = ((s.st_mtime_ns, s.st_size), P)
            P = _sure[name][1]
            for r in (r for k in sorted(keys & P.keys()) for r in P[k]):
                if (name == "corrections" or r["err"] <= .2):
                    if r["t"] and not r.get("part"):
                        out[r["page"], r["line"]] = dict(r, src=name)
                    elif not r["t"]:
                        out.pop((r["page"], r["line"]), None)
    return [dict(r, t=clean(MARKS.sub("", r["t"]))) for r in out.values() if r["w"] / 8 > len(r["t"]) and r["w"] <= 3200]


def practise(rec, rows, start, steps=24, lr=1e-3):
    """A short lesson on a few lines, starting from the general reader."""
    import random
    import torch
    from .train import Lines, collate
    rec.net.nn.load_state_dict(start)
    rec.net.nn.train()
    ds, ctc, rng = Lines(rows, rec.codec, True), torch.nn.CTCLoss(zero_infinity=True), random.Random(0)
    opt = torch.optim.AdamW(rec.net.nn.parameters(), lr=lr, weight_decay=0)
    for s in range(steps):
        x, ws, y, yl, _ = collate([ds[i] for i in rng.sample(range(len(ds)), min(4, len(ds)))])
        for g in opt.param_groups:
            g["lr"] = lr * min(1, (s + 1) / 5) * (1 - s / steps * .8)
        o, l = rec.logits(x, ws)
        loss = ctc(o.float().log_softmax(1).permute(2, 0, 1), y, l.cpu().long(), yl)
        opt.zero_grad(set_to_none=True)
        if torch.isfinite(loss):
            loss.backward()
            torch.nn.utils.clip_grad_norm_(rec.net.nn.parameters(), 1.)
            opt.step()
    rec.net.nn.eval()
    return rec


def wrong(rec, rows):
    from .train import evaluate
    e = evaluate(rec, rows, 9000)
    n = {}
    for r in rows:
        n[r["src"]] = n.get(r["src"], 0) + len(skeleton(r["t"]))
    return sum(e[s] * n[s] for s in e) / max(1, sum(n.values()))


def teach_hand(rec, key, say=print):
    """Learn on half the known lines, test on the other half, and the other way round. Only if that reads better is the
    lesson given on all of them and the manuscript read again."""
    name, keys = group(key)
    rows = lessons(keys)
    if len(rows) < 6:
        raise ValueError(f"Teach at least 6 lines of this manuscript first. It has {len(rows)}.")
    rows = sorted(rows, key=lambda r: (r["src"] != "corrections", r["page"], r["line"]))[:60]
    start = {k: v.detach().clone() for k, v in rec.net.nn.state_dict().items()}
    a, b = rows[::2], rows[1::2]
    steps = min(60, max(24, len(rows) * 2))
    say(dict(step="Reading what it knows already"))
    before = (wrong(rec, a) + wrong(rec, b)) / 2
    say(dict(step="Learning this hand on half of the lines"))
    after = wrong(practise(rec, a, start, steps), b) / 2
    say(dict(step="Learning on the other half, to be sure"))
    after += wrong(practise(rec, b, start, steps), a) / 2
    res = dict(lines=len(rows), before=round(before, 4), after=round(after, 4), kept=after < before * .95, pages=len(keys))
    if not res["kept"]:
        rec.net.nn.load_state_dict(start)
        rec.net.nn.eval()
        return res
    say(dict(step="Learning from all of them and reading the manuscript again"))
    practise(rec, rows, start, steps)
    c = index.connect()
    for k in keys:
        if (PAGES / f"{k}.json").exists():
            ims = page_crops(k)[2]
            index.save(c, rec, k, ims, rec.read(ims, 16))
            c.execute("update page set model=? where page=?", (f"hand-{int(time.time())}", k))
    c.commit()
    if len(keys) > 1:                                                 # leaves added later can use it too
        import torch
        HANDS.mkdir(parents=True, exist_ok=True)
        arch = "big" if type(rec).__name__ == "BigReader" else "phoenix"
        torch.save(dict(state={k: v.cpu() for k, v in rec.net.nn.state_dict().items()}, codec=rec.codec.c2l, arch=arch), HANDS / f"{name}.pt")
    note(name, res)
    return res


TAUGHT = ROOT / "data/taught.json"


def note(name, res):
    t = json.loads(TAUGHT.read_text(encoding="utf-8")) if TAUGHT.exists() else {}
    t[name] = dict(res, when=int(time.time()))
    p = TAUGHT.with_suffix(".part")
    p.write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    p.replace(TAUGHT)


# ---------------------------------------------------------------- how far each manuscript has come
def progress(cat):
    """-> per script: how many manuscripts are taught, known from a book, or still read by guesswork; and who needs help"""
    fixed = {}
    for p, _ in library.corrections(whole=True):
        fixed[p] = fixed.get(p, 0) + 1
    known = {}
    if (PACK / "matched.jsonl").exists():
        for l in open(PACK / "matched.jsonl", encoding="utf-8"):
            p = json.loads(l)["page"]
            known[p] = known.get(p, 0) + 1
    sure = dict(sqlite3.connect(index.DB).execute("select page,conf from page")) if index.DB.exists() else {}
    taught = json.loads(TAUGHT.read_text(encoding="utf-8")) if TAUGHT.exists() else {}
    by, need = {}, []
    for k, r in cat.items():
        s = by.setdefault(r["script"] or "unknown", dict(taught=0, known=0, some=0, alone=0))
        f, m = fixed.get(k, 0), known.get(k, 0)
        s["taught" if f >= 3 else "known" if m >= 8 else "some" if m or f else "alone"] += 1
        if r["split"] == "train" and f < 6 and m < 4 and .45 < sure.get(k, 0) < .8:
            need.append((abs(sure[k] - .66) - (.12 if r["script"] in ("nastaliq", "ruqah", "thuluth") else 0) - (.2 if f else 0), k, f, sure[k]))
    need.sort()
    return dict(scripts=by, need=[dict(key=k, lines=f, sure=round(s, 2)) for _, k, f, s in need[:12]], total=sum(fixed.values()), today=today(), hands=len(taught))


def today():
    d, n = time.strftime("%Y-%m-%d"), set()
    if library.CJ.exists():
        for l in open(library.CJ, encoding="utf-8"):
            r = json.loads(l)
            if r["t"] and time.strftime("%Y-%m-%d", time.localtime(r.get("when") or 0)) == d:
                n.add((r["page"], r["line"]))
    return len(n)


def again():
    """After the general reader has changed: every manuscript that had a lesson gets it again from the new one."""
    from .core import open_reader
    t = json.loads(TAUGHT.read_text(encoding="utf-8")) if TAUGHT.exists() else {}
    for name in t:
        keys = [f.stem for f in (ROOT / "data/uploads").glob(f"up_*_{name[4:]}_*.*")] if name.startswith("doc_") else [name]
        try:
            print(name, teach_hand(open_reader(), keys[0], lambda e: None), flush=True)
        except (ValueError, IndexError, OSError) as e:
            print(name, e, flush=True)


if __name__ == "__main__" and sys.argv[1] == "again":
    again()
elif __name__ == "__main__":
    from .core import open_reader
    print(teach_hand(open_reader(), sys.argv[2]))

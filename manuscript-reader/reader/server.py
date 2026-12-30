"""The app. python -m reader.server  -> http://localhost:8790   (this computer only)"""
from . import moon, QUIET, ROOT, WINDOWS, runs
from . import layout, night, outside
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import index, intake, library, objects, teach
from .catalog import records, split_of
from . import memory, quiet
from .lines import Ahead
from .harvest import PAGES, key_of, page_crops, page_lines
from .pack import PACK, small
from .library import corrections
from .text import clean, skeleton

APP, UP = ROOT / "app", ROOT / "data/uploads"
PORT = int(os.environ.get("READER_PORT", 8790))
FRAMES = "frame-ancestors 'self' https://mooon.site http://localhost:* http://127.0.0.1:*"      # only Moon may show the reader inside its own page
gpu, job = threading.Lock(), dict(p=None, log=None, what="")
_m = {}


def models():
    """Loaded on first use; the reader reloads itself when training saves a better one."""
    from .core import BEST_MODEL, LineFinder, open_reader
    v = BEST_MODEL.stat().st_mtime if BEST_MODEL.exists() else 0
    if _m.get("v") != v:
        _m.update(v=v, rec=open_reader())
    if "find" not in _m:
        _m["find"] = LineFinder()
    return _m["find"], _m["rec"]


print("Loading the catalogue...", flush=True)
CAT = {}
for _r in records():
    for _i, _f in enumerate(_r["files"]):
        CAT[key_of(_r, _i)] = dict(_r, file=_f, skel=skeleton(" ".join([_r["title"], _r["author"], _r["call"]])).lower())
for _f in UP.glob("up_*.*"):
    CAT[_f.stem] = dict(id=_f.stem, call=_f.stem[3:], file=str(_f), title=_f.stem[14:], author="", date="", opening=[],
                        script=None, lines=None, split="train", skel=skeleton(_f.stem).lower())

for _f in (ROOT / "data/turned").glob("*.jpg"):                      # photographed sideways: the upright copy is shown
    if _f.stem in CAT:
        CAT[_f.stem]["file"] = str(_f)


def brief(k):
    r = CAT[k]
    return dict(key=k, title=r["title"], author=r["author"], call=r["call"], date=r["date"], script=r["script"])


def _hand(key):
    """What the trained script classifier says about this page, if it has been trained."""
    f = ROOT / "data/hands.json"
    if f.exists():
        v = f.stat().st_mtime
        if _m.get("hv") != v:
            _m.update(hv=v, hands=json.loads(f.read_text(encoding="utf-8")))
        if key in _m["hands"]:
            return _m["hands"][key]
    if "rec" in _m and (ROOT / "models/mine/hands.pt").exists():     # a picture added later
        from .hands import guess
        with gpu:
            return guess(_m["rec"], page_crops(key)[2])
    return None


def read(key, first=True):
    from .core import BEST_MODEL
    c = index.connect()
    got = c.execute("select model from page where page=?", (key,)).fetchone()
    now = f"best-{int(BEST_MODEL.stat().st_mtime)}" if BEST_MODEL.exists() else "phoenix"
    if not (PAGES / f"{key}.json").exists() or not got or (got[0].rstrip("+") != now and not got[0].startswith("hand") and not background()):   # an older reading will do while training
        AHEAD.read(key, CAT[key]["file"], first)
        got = c.execute("select model from page where page=?", (key,)).fetchone()
    d = page_lines(key)
    if d.get("turned"):                                              # put upright since the app was started
        CAT[key]["file"] = str(ROOT / "data/turned" / f"{key}.jpg")
    rows = {x[0]: x for x in c.execute("select n,text,conf,chars from line where page=?", (key,))}
    kind = layout.kinds(d["lines"], d["size"])
    rows = [rows[n] for n in sorted(teach.order(d["lines"]), key=lambda n: kind[n] == "margin") if n in rows]      # notes from the margin after the text they stand beside
    fix = corrections(key)
    lines = [dict(n=n, text=t, conf=p, chars=json.loads(ch), fixed=fix.get((key, n)), base=d["lines"][n]["base"],
                  poly=d["lines"][n]["poly"], **({"kind": kind[n]} if kind[n] in ("margin", "heading") else {}), **({"added": True} if d["lines"][n].get("added") else {})) for n, t, p, ch in rows]
    half = {n for (p, n) in fix if (p, n) not in library.corrections(key, True)}
    for l in lines:
        W = memory.placed(l["chars"], l["text"], l["fixed"])
        tips = memory.suggest(key, l["n"], W)
        l.update(**({"w": [w[:4] for w in W], "part": l["n"] in half} if l["fixed"] else {}), **({"tips": tips} if tips else {}))
    r = CAT[key]
    return dict(**brief(key), size=d["size"], lines=lines, opening=r["opening"], heldback=r["split"] != "train",
                hand=_hand(key), objects=objects.get(key, r["file"], d), model="your reader, after its own lesson on this hand" if got[0].startswith("hand") else "your trained reader" if got[0].startswith("best") else "Phoenix, not yet trained on your pages", careful=got[0].endswith("+"), both=got[0].endswith("++"),
                mended=[list(x) for x in c.execute("select n,was,now from mended where page=? order by n", (key,))],
                hidden=[n for n, l in enumerate(d["lines"]) if l.get("hidden")], lessons=len(teach.lessons(teach.group(key)[1])), leaves=len(teach.group(key)[1]))


def map_lines(r):
    """Where every letter of a page stands: [letter, from, to, how sure, which word]"""
    out = []
    for l in r["lines"]:
        L = []
        if l["fixed"]:                                               # corrected by hand: its letters share the ground of their word
            for w, (t, a, b, *_) in enumerate(l.get("w") or []):
                t = [c for c in t if not unicodedata.combining(c)]
                s = (b - a) / max(1, len(t))
                L += [[c, b - (i + 1) * s, b - i * s, 1.0, w] for i, c in enumerate(t)]
        else:
            w, fresh = 0, True
            for c, a, b, p in l["chars"]:
                if c == " ":
                    w, fresh = w + (not fresh), True
                else:
                    L.append([c, a, b, p, w])
                    fresh = False
        out.append(dict(n=l["n"], base=l["base"], poly=l["poly"], letters=L))
    return out


def reader_for(key):
    """The general reader, or the one that had lessons on this manuscript's other leaves."""
    f = teach.HANDS / f"{teach.group(key)[0]}.pt"
    if len(teach.group(key)[1]) > 1 and f.exists():
        if _m.get("own") != (f, f.stat().st_mtime):
            from .core import open_reader
            _m.update(own=(f, f.stat().st_mtime), ownrec=open_reader(f))
        return _m["ownrec"]
    return models()[1]


def known(key):
    if key not in CAT:
        raise ValueError("That page is not in the collection")
    return key


def paste(key, text):
    if len(skeleton(text)) < 12:
        raise ValueError("Paste at least one full line of the text.")
    if len(text) > 60000:
        raise ValueError("That is too long. Paste only the part around this page.")
    p = read(known(key))
    with gpu:
        got = teach.propose(reader_for(key), key, text, [(l["n"], l["text"]) for l in p["lines"]], page_crops(key)[2])
    if not got:
        raise ValueError("This text was not found on the page. Check that it is the same passage, or that the reader found the lines.")
    return dict(lines=got, total=len(p["lines"]))


def words_to_tap(n=6, skip=()):
    out = []
    for p, ln, text, i, x0, x1 in teach.one_word_short(CAT):
        if f"{p}/{ln}" in skip:
            continue
        with gpu:
            ch = teach.choices(models()[1], page_crops(p)[2][ln], text, i)
        out.append(dict(**brief(p), n=ln, words=text.split(), i=i, x0=x0, x1=x1, choices=[c for c, _ in ch]))
        if len(out) == n:
            break
    return dict(cards=out, today=teach.today())


def new_line(key, points):
    n = teach.add_line(known(key), CAT[key]["file"], points)
    with gpu:
        rec = reader_for(key)
        im = page_crops(key)[2][n]
        t, p, ch = rec.read([im])[0]
    c = index.connect()
    c.execute("insert or replace into line values(?,?,?,?,?,?)", (key, n, t, skeleton(t), round(p, 3), json.dumps(index.pack_chars(rec, ch, im), ensure_ascii=False)))
    c.commit()
    return n


def hand_events(d):
    """Lessons for one manuscript, step by step."""
    import queue
    key, q = known(d["key"]), queue.Queue()
    if _m.get("lesson"):
        raise ValueError("Another manuscript is having its lesson. Wait a moment.")
    have = len(teach.lessons(teach.group(key)[1]))
    if have < 6:
        raise ValueError(f"Teach at least 6 lines of this manuscript first. It has {have}.")
    for k in teach.group(key)[1]:
        read(k)
    busy = heavy()

    def work():
        try:
            from .core import open_reader
            rec = open_reader(dev="cpu" if busy else None)
            if busy:
                import torch
                torch.set_num_threads(4)
                q.put(dict(done=teach.teach_hand(rec, key, q.put)))
            else:
                with gpu:
                    q.put(dict(done=teach.teach_hand(rec, key, q.put)))
        except Exception as e:
            q.put(dict(error=f"{e}" or type(e).__name__))
        finally:
            _m["lesson"] = False
    _m["lesson"] = True
    threading.Thread(target=work, daemon=True).start()
    yield dict(step="Getting ready" + (". The long training is using the graphics card, so this takes a few minutes" if busy else ""))
    while True:
        e = q.get()
        yield e
        if "done" in e or "error" in e:
            return


def add_lessons(name, body):
    """Transcribed pages from Transkribus, eScriptorium or kraken."""
    from . import lessons
    if body[:2] != b"PK":
        raise ValueError("Please choose a ZIP file with pictures and their PAGE or ALTO files.")
    lessons.OWN.mkdir(parents=True, exist_ok=True)
    f = lessons.OWN / (re.sub(r"[^\w\-]+", "_", name.rsplit(".", 1)[0])[:60] + ".zip")
    new = not f.exists()
    if not new:
        raise ValueError("A file with this name was added before.")
    f.write_bytes(body)
    try:
        pages, lines = lessons.add(f)
    except Exception:
        f.unlink(missing_ok=True)
        raise
    return dict(pages=pages, lines=lines)


def correct(key, n, text, via="line", part=False):
    if key not in CAT:
        raise ValueError("That page is not in the collection")
    _, raw, ims = page_crops(key)
    read_, _ = reading(key, n)
    was = corrections(key).get((key, n)) or read_
    library.correct(key, n, text, CAT[key]["split"], raw[n], ims[n].width, part)
    memory.note(key, n, read_, was, text, via, part)


def reading(key, n):
    """A line as the computer read it, with its letters."""
    t = index.connect().execute("select text,chars from line where page=? and n=?", (known(key), n)).fetchone()
    return (t[0], json.loads(t[1])) if t else ("", [])


_g = {}


def gathering():
    return bool(_g.get("p") and _g["p"].poll() is None)


def put_word(d):
    """Words i to j of a line become what was typed: another word, two words, or one."""
    key, n, i, j, text = known(d["key"]), int(d["n"]), int(d["i"]), int(d["j"]), clean(str(d["text"]))
    if not text or len(text) > 200:
        raise ValueError("Type the word first.")
    t, ch = reading(key, n)
    have = {(r["page"], r["line"]): r for r in library.recent(10 ** 9, True)}.get((key, n))
    now = [w[0] for w in memory.placed(ch, t, have and have["text"])]
    if not 0 <= i < j <= len(now) or " ".join(now[i:j]) != d["was"]:
        raise ValueError("This line has changed. Open the page again.")
    new = " ".join(now[:i] + text.split() + now[j:])
    W = memory.placed(ch, t, new)
    whole = bool(have and not have["part"]) or memory.finished(W)
    correct(key, n, new, str(d.get("via") or "word"), not whole)
    return dict(line=line_now(key, n), whole=whole)


def put_letters(d):
    """Letters the person has named: each goes under its right letter, and its word on the page is put right."""
    from . import letters
    to, words, lessons = clean(str(d["to"])), 0, 0
    if to and (len(to) > 2 or not all(c in teach.AFTER for c in to)):
        raise ValueError("Choose one Arabic letter.")
    for x in d["items"][:200]:
        key, n, w, k = known(x["key"]), int(x["n"]), int(x["w"]), int(x["k"])
        t, ch = reading(key, n)
        raw = t.split()
        if not (0 <= w < len(raw) and 0 <= k < len(raw[w]) and raw[w][k] == x["c"]):
            continue                                                # the page was read again meanwhile
        letters.say(key, n, w, k, x["c"], to)
        have = {(r["page"], r["line"]): r for r in library.recent(10 ** 9, True)}.get((key, n))
        if not to or have and not have["part"]:
            continue                                                # a line the person confirmed is not touched
        W = memory.placed(ch, t, have and have["text"])
        at = next((i for i, v in enumerate(W) if v[4:6] == [w, w + 1] and v[0] == raw[w]), None)
        if at is None:
            continue                                                # this word was put right before
        new = raw[w][:k] + to + raw[w][k + 1:]
        text = " ".join([v[0] for v in W[:at]] + [new] + [v[0] for v in W[at + 1:]])
        after = memory.placed(ch, t, text)
        whole = memory.finished(after, (at,))
        if new != raw[w] or whole:
            correct(key, n, text, "letter", not whole)
            words += new != raw[w]
            lessons += whole
    return dict(words=words, lessons=lessons)


def line_now(key, n):
    """What a line says after an edit, for the screen."""
    t, ch = reading(key, n)
    r = {(r["page"], r["line"]): r for r in library.recent(10 ** 9, True)}.get((key, n))
    W = memory.placed(ch, t, r and r["text"])
    return dict(fixed=r and r["text"], part=bool(r and r["part"]), w=[w[:4] for w in W], tips=memory.suggest(key, n, W))


def added_files():
    """name -> pages of every added file, in page order"""
    files = {}
    for k in sorted(k for k in CAT if k.startswith("up_")):
        files.setdefault(re.sub(r"_\d{3,}x*$", "", CAT[k]["title"]), []).append(k)
    return files


def recent_files():
    """Added files with something to read already: finished ones first, the newest reading on top."""
    c = index.connect()
    c.execute("create table if not exists done(page text primary key, at real)")
    for k, in c.execute("select page from page where page like 'up~_%' escape '~' and page not in (select page from done)").fetchall():
        f = PAGES / f"{k}.json"                                     # read before this was kept: its lines were found at that time
        c.execute("insert or ignore into done values(?,?)", (k, f.stat().st_mtime if f.exists() else 0))
    c.commit()
    at, out = dict(c.execute("select page,at from done")), []
    for name, K in added_files().items():
        got = [k for k in K if k in at]
        if got:
            out.append(dict(key=got[0], name=re.sub(r"_+", " ", name).strip(), pages=len(K), read=len(got), at=max(at[k] for k in got)))
    return sorted(out, key=lambda f: (f["read"] < f["pages"], -f["at"]))


def search(q="", script="", has="", limit=60):
    """Manuscripts only: titles, authors and numbers, plus words inside the pages even where letters were misread."""
    f, fix = library.facts() if has in ("stamp", "decoration", "red") else {}, corrections() if has == "corrected" else {}
    book = library.matched() if has == "book" else holding(has) if has in ("verse", "saying", "date", "note") else set()
    done = {p for p, _ in fix}

    def ok(k):
        return (not script or CAT[k]["script"] == script) and (
            not has or (k in done if has == "corrected" else k in book if has in ("book", "verse", "saying", "date", "note") else f.get(k, {}).get(has, 0) > 0))
    s = skeleton(q).lower()
    keys = [k for k in CAT if k.startswith("up_")][::-1] + [k for k in CAT if not k.startswith("up_")]
    named = [k for k in keys if (not s or s in CAT[k]["skel"]) and ok(k)]
    home = not (s or script or has)
    hits, n = library.find(q, 400) if s else ([], 0)
    hits = [h for h in hits if h[0] in CAT and ok(h[0])]
    if script or has:
        n = len(hits)
    return dict(books=[brief(k) for k in ([k for k in named if not k.startswith("up_")] if home else named)[:limit]], recent=recent_files() if home else [], total=len(named), pages=n, read=index.connect().execute("select count(*) from page").fetchone()[0],
                lines=[dict(**brief(p), n=ln, text=t, off=e) for p, ln, t, e, _ in hits[:80]])


def _spare():
    """Free memory of the graphics card, in MB."""
    try:
        return int(subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                  timeout=5, creationflags=QUIET).stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


WAY = ROOT / "data/way.json"


def way():
    """fast; careful: every page is looked at several times; earlier: one page at a time, training never waits,
    and every question goes to the language model."""
    try:
        w = json.loads(WAY.read_text(encoding="utf-8")).get("way")
    except (OSError, ValueError, AttributeError):
        w = ""
    return w if w in ("careful", "earlier") else "fast"


def fast():
    return way() != "earlier"


def set_way(way):
    if way not in ("fast", "careful", "earlier"):
        raise ValueError("Choose one of the three ways.")
    t = WAY.with_suffix(".part")
    t.write_text(json.dumps(dict(way=way)), encoding="utf-8")
    t.replace(WAY)


talk = dict(n=0, until=0., on=False, vain="")


def card(wait=25):
    """Training steps aside while the person needs the graphics card. -> True when the card is ours"""
    if not fast():
        return not heavy()
    quiet.please(45)
    b = " ".join(background() or []) if heavy() else ""
    if not b:
        return True
    end = time.time() + (wait if talk["vain"] != b else 1)
    while not quiet.free():
        if time.time() > end:
            talk["vain"] = b                                        # a step that cannot step aside: share the card with it
            return False
        time.sleep(.2)
    return True


def before_page(key, first):
    """Pages wait while a question is answered; one that somebody has just opened does not."""
    from . import ask
    while fast() and not first and (talk["n"] or time.time() < talk["until"]):
        quiet.please(45)
        time.sleep(.3)
    if not first and talk["on"]:
        talk["on"] = False
        ask.rest()                                                  # the language model makes room for the pages
    if not card():
        time.sleep(1 if fast() else 2)                              # breathe: this PC goes down under a full load


AHEAD = Ahead(before_page, lambda: {"careful": "careful", "earlier": "plain"}.get(way(), ""))


class Talking:
    """While this is open, the graphics card belongs to a question."""
    def __enter__(self):
        talk["n"] += 1
        if fast():
            quiet.please(120)
        self.ours = card(12)
        return self

    def __exit__(self, *_):
        busy = any(j["state"] in ("waiting", "making", "reading") for j in intake.JOBS)
        talk.update(n=talk["n"] - 1, until=time.time() + (15 if busy else 0), on=True)
        if fast():
            quiet.please(100)                                           # the next question usually comes soon


def warm_model():
    """Someone is about to ask: training steps aside and the language model is loaded meanwhile."""
    from . import ask
    if talk["n"] or not fast():
        return
    with Talking() as t:
        if t.ours or _spare() > 5600:
            ask.warm()


def called_():
    return {k: " ".join(x for x in (v["title"], v["author"]) if x)[:160] for k, v in CAT.items()}


def record_(k):
    return dict(library.details(CAT[k]["id"]), call=[CAT[k]["call"]])


def ask_events(d):
    from . import ask
    if fast() and "catalogue" in d.get("kinds", []) and ask.quick(str(d.get("q", ""))[:500], called_(), record_):
        yield from _ask_events(d, True)                             # the catalogue answers; nobody has to step aside
        return
    with Talking() as t:
        yield from _ask_events(d, t.ours)


def _ask_events(d, ours):
    from . import ask
    names = ask.titles()
    kinds = [k for k in d.get("kinds", []) if isinstance(k, str)]
    b = d.get("before")
    b = dict(q=str(b.get("q", "")), a=str(b.get("a", ""))) if isinstance(b, dict) and b.get("q") and b.get("a") else None
    slow, called = not ours and not ask.loaded() and _spare() < 5600, called_()
    for e in ask.answer(str(d.get("q", "")), kinds, gpu=not slow, before=b, called=called, record=record_ if fast() else None):
        if "found" in e:
            e = dict(slow=slow, found=[dict(kind=r["kind"], ref=r["ref"], p=r["p"], a=r["a"], b=r["b"], text=r["text"], q=r["q"],
                                 title=(CAT[r["ref"]]["title"] or CAT[r["ref"]]["call"]) if r["ref"] in CAT else names.get(r["ref"], r["ref"])) for r in e["found"]])
        yield e


def broadcast_facts(d):
    """-> what the talk is about, and everything it may say"""
    if not d.get("key"):
        text = str(d.get("text", ""))[:6000]
        refs = [str(x)[:900] for x in d.get("refs", [])[:4]] if isinstance(d.get("refs"), list) else []
        return str(d.get("q", ""))[:300], "\n".join([text, *refs])
    k = known(d["key"])
    r = CAT[k]
    skip = ("Shelf class", "References")
    label = {"Title": "عنوان الكتاب", "Other title": "عنوان آخر", "Author": "مؤلف الكتاب وسنوات حياته", "Date": "تاريخ نسخ هذه النسخة بيد الناسخ (وليس تاريخ التأليف)", "Size": "حجم النسخة",
             "Paper, ink and script": "الورق والحبر والخط", "Notes": "ملاحظات الفهرس", "Owners": "من ملك هذه النسخة أو استعارها", "Stamps and decoration": "أختام وتعليقات", "Binding": "التجليد",
             "People and works": "أشخاص وأعمال متصلة", "About": "الكتاب الذي يشرحه أو يعلق عليه", "Subject": "الموضوع", "Copies elsewhere": "نسخ في مكتبات أخرى", "Held by": "مكان الحفظ"}
    rows = [f"{label.get(name, name)}: {' '.join(v)}" for name, v in library.details(r["id"]) if name not in skip]
    got = [l["fixed"] or l["text"] for l in read(k)["lines"] if l["fixed"] or (l["text"] and l["conf"] >= .85)]
    of = dict(library.details(r["id"]))                              # sums are done here: a language model is bad at them
    life = re.search(r"(\d{2,4})\s*-\s*(\d{2,4})\s*هـ", " ".join(of.get("Author", [])))
    if made := re.search(r"(\d{3,4})\s*هـ", " ".join(of.get("Date", [])[:1])):
        now_h, y = round((time.localtime().tm_year - 622) * 1.0307), int(made[1])
        if 200 < y <= now_h:
            rows.append(f"مضى على نسخ هذه النسخة نحو {now_h - y} سنة هجرية")
            if life and y > int(life[2]):
                rows.append(f"نُسخت بعد وفاة المؤلف بنحو {y - int(life[2])} سنة")
    near = [CAT[x]["title"] for x, _ in library.same_work(k, CAT) if x in CAT and CAT[x]["title"]][:3]
    return r["title"] or r["call"], "\n".join(["\n".join(rows)[:3200], *(["نسخ أخرى من هذا العمل في المجموعة: " + "، ".join(near)] if near else []),
                                              *(["من نص الصفحة المصورة (قراءة آلية): " + " … ".join(got)[:1500]] if got else [])])


def broadcast_events(d):
    from . import ask, voice
    lang = "ar" if d.get("lang") == "ar" else "en"
    topic, facts = broadcast_facts(d)
    f = ROOT / "cache/talks" / (hashlib.sha1(f"5|{lang}|{topic}|{facts}".encode()).hexdigest() + ".json")
    if f.exists() and not d.get("fresh"):
        yield from json.loads(f.read_text(encoding="utf-8"))
        return
    with Talking() as t:
        slow, out = not t.ours and not ask.loaded() and _spare() < 5600, []
        yield dict(slow=slow, topic=topic)
        for e in voice.talk(topic, facts, lang, gpu=not slow):
            if fast():
                quiet.please(60)
            out.append(e)
            yield e
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


def voice_of(d):
    from . import voice
    if isinstance(d.get("turns"), list):                             # the whole broadcast in one file
        from concurrent.futures import ThreadPoolExecutor
        T = [x for x in d["turns"][:24] if isinstance(x, dict) and x.get("text")]
        with ThreadPoolExecutor(3) as e:
            return b"".join(e.map(lambda x: voice.speak(str(x["text"]), x.get("woman"), str(d.get("voice", "")))[0], T))
    b, W = voice.speak(str(d.get("text", "")), d.get("woman"), str(d.get("voice", "")))
    return dict(mp3=base64.b64encode(b).decode(), words=W)


def translate_events(d):
    """The page in another language, passage by passage."""
    with Talking():
        for e in _translate_events(d):
            if fast():
                quiet.please(60)
            yield e


def _translate_events(d):
    from . import translate
    k = known(d["key"])
    p = read(k)
    said = [x for x, w in (("ar", "عرب"), ("fa", "فارس"), ("tr", "ترك")) if any(w in v or w + "ية" in v for f, vs in library.details(CAT[k]["id"]) if f == "Language" for v in vs)] if k in CAT and not k.startswith("up_") else []
    b = library.books_on(k)
    printed = b[0]["lines"] if b and b[0]["err"] <= .2 and b[0]["share"] >= .3 else {}
    return translate.run(p["lines"], str(d.get("to", "en")), said, d.get("src") or None, printed, gpu=_spare() > 5000)


def suggest(n=4):
    """Questions the catalogue or the pages can answer, from well-described manuscripts."""
    import random
    ok = [r for k, r in CAT.items() if r["title"] and r["author"] and not k.startswith("up_") and 6 < len(r["title"].split("/")[0]) < 60 and "[" not in r["title"]]
    out = []
    for r, form in zip(random.sample(ok, min(n, len(ok))), random.sample(["من مؤلف كتاب {t}؟", "ما أول مخطوط {t}؟", "كم ورقة في مخطوط {t}؟", "ما خط مخطوط {t} ولون حبره؟", "هل على مخطوط {t} ختم أو تملك؟"], 5)):
        out.append(form.format(t="«" + r["title"].split("/")[0].strip(" .:،") + "»"))
    return out


def ask_picture(d):
    """Questions about how a page looks. Needs the graphics card."""
    from . import ask
    from .core import open_page
    if not card(20) and _spare() < 5600:
        raise ValueError("The reader is training and needs the graphics card. Ask about pictures when that has finished.")
    m = next((x for x in ask.wake() if "vl" in x), None)
    if not m:
        raise ValueError("No picture model was found in Ollama (qwen3-vl).")
    if d.get("doc"):
        from . import shelf
        im, about = shelf.picture(int(d["doc"]), int(d["p"]), 1300), ""
    else:
        im = open_page(CAT[d["key"]]["file"]).copy()
        about = "Catalogue record: " + "; ".join(f"{k}: {' '.join(v)}" for k, v in library.details(CAT[d["key"]]["id"]))[:1500]
    im.thumbnail((1300, 1300))
    f = io.BytesIO()
    im.save(f, "JPEG", quality=88)
    q = str(d.get("q", "")).strip()[:400] or "Describe this page."
    msg = [dict(role="system", content="You describe pictures of old Arabic and Persian pages: layout, script style, drawings, stamps, damage. Say only what can be seen. "
                "If you are not sure, say so. Do not guess dates, names or a reading of words you cannot read clearly. Answer in the language of the question, briefly."),
           dict(role="user", content=f"{about}\n\nQuestion: {q}".strip())]
    for x in ask.chat(msg, True, m, 500, [base64.b64encode(f.getvalue()).decode()]):
        yield dict(piece=x)
    yield dict(done=True)


def heavy():
    b = background()
    return bool(b and b[0] not in ("reader.objects", "reader.shelf", "reader.ask", "reader.books", "reader.finds", "reader.translate", "tools.fetch")) or bool(job["p"] and job["p"].poll() is None)


def holding(what):
    """Pages with a verse, a date, or a note by a copyist or an owner."""
    from . import finds
    c = finds.store()
    if what == "note":
        return {p for p, f in c.execute("select page,found from page where notes>0") if any(f'"kind": "{k}"' in f for k in ("copyist", "end", "owner", "endowment", "checked"))}
    return {p for p, in c.execute(f"select page from page where {dict(verse='verses', saying='sayings').get(what, 'dates')}>0")}


def both(key):
    """The page as the fast reader and as the large reader see it, line under line. Changes nothing that is stored."""
    from . import two
    from .text import distance
    if not two.ready():
        raise ValueError("The large reader is not on this computer.")
    p = read(known(key))
    with gpu:
        got = two.page(key, page_crops(key)[2])
    rows = []
    for l in p["lines"]:
        a, b = got["fast"][l["n"]], got["large"][l["n"]]
        if not a and not b:
            continue
        x, y = two.words(a, b)
        r = dict(n=l["n"], fast=x, large=y, same=not any(d for _, d in x + y))
        if l["fixed"]:                                               # a person said what stands here: count the wrong letters of each
            t = skeleton(l["fixed"])
            r.update(truth=l["fixed"], off=[distance(skeleton(a), t), distance(skeleton(b), t)])
        rows.append(r)
    return dict(rows=rows, differ=sum(not r["same"] for r in rows), scores=two.scores())


def wise_facts(key):
    """People, hadith with the ruling of a named scholar, and what else is known of the page. No language model."""
    from . import finds, tafsir, wise
    p = read(known(key))
    W = [(w, l["n"]) for l in p["lines"] for w in (l.get("fixed") or l["text"] or "").split() if skeleton(w)]
    words, f = [w for w, _ in W], finds.look(p["lines"])
    at = lambda x: dict(lines=list(dict.fromkeys(n for _, n in W[x["a"]:x["b"] + 1])), said=" ".join(words[x["a"]:x["b"] + 1]))
    S = [dict(text=x["text"], book=x["book"], volume=x["volume"], page=x["page"], also=x["also"], lines=x["lines"], ruling=wise.ruling(x)) for x in f["sayings"]]
    good = sum(l["conf"] >= .8 for l in p["lines"] if l["text"]) / max(1, sum(bool(l["text"]) for l in p["lines"]))
    return dict(days=f["dates"], people=[dict(x, **at(x)) for x in wise.people(words)], hadith=S, verses=[dict(name=v["name"], en=v["en"], sura=v["sura"], verse=v["verse"], to=v["to"], text=v["text"], lines=v["lines"], tafsir=tafsir.look(v["sura"], v["verse"])) for v in f["verses"]], dates=len(f["dates"]), notes=len(f["notes"]), sure=round(good, 2), words=len(words))


def ms_of(key):
    """The manuscript a page belongs to, as reader/links.py names it"""
    return CAT[known(key)]["id"]


def web(key):
    """The mind map of a manuscript: branches, each with the things it is tied to"""
    from . import discover, links
    ms, k, out = ms_of(key), known(key), []
    r, D = CAT[k], discover.load()
    add = lambda kind, items: items and out.append(dict(kind=kind, items=items))
    ms_item = lambda i, sub="": dict(name=CAT[i]["title"] or CAT[i]["call"], sub=" · ".join(x for x in (CAT[i]["call"], sub) if x), key=i)
    who = [(role, p) for p in D["P"].values() for role, L in p["roles"].items() if ms in L]
    for role in ("author", "copyist", "about", "other"):
        add(role, [dict(name=p["name"], sub=p["dates"], share=["catalogued", discover._key(p["name"])], n=len({i for L in p["roles"].values() for i in L}) - 1) for q, p in who if q == role][:5])
    if r.get("date"):
        add("date", [dict(name=re.sub(r"\s+", " ", r["date"]).strip(" .[]"))])
    add("subject", [dict(name=s) for s in links.subjects_of(ms)[:4]])
    add("work", [dict(name=x["title"], sub=x["author"], share=["work", w], n=len(x["links"]) - 1) for w, x in D["F"].items() if ms in x["links"]][:5])
    if links.ready():
        T = links.ties(ms)
        for kind in ("person", "verse", "hadith"):
            add(kind, [dict(name=x["name"], page=x["page"], share=[kind, x["what"]], n=x["others"]) for x in T.get(kind, [])])
        add("meaning", [ms_item(i, f"{round(100 * s)}%") for i, s in links.near(ms, 7) if i in CAT])
    return dict(key=k, title=r["title"] or r["call"], sub=" · ".join(x for x in (r["call"], r["author"]) if x), branches=out)


def web_share(kind, what, key):
    """Everything else tied to the same person, work, verse or hadith"""
    from . import discover, links, tafsir
    ms, D = ms_of(key), discover.load()
    if kind == "catalogued":
        L = sorted({i for v in D["P"].get(what, {}).get("roles", {}).values() for i in v})
    elif kind == "work":
        L = list(D["F"].get(what, {}).get("links", {}))
    else:
        L = links.share(kind, what, ms)
    L = [i for i in L if i in CAT and i != ms]
    more = tafsir.look(*map(int, what.split(":"))) if kind == "verse" and re.fullmatch(r"\d+:\d+", what) else []
    return dict(all=len(L), items=[dict(key=i, title=CAT[i]["title"] or CAT[i]["call"], call=CAT[i]["call"], author=CAT[i]["author"]) for i in L[:40]], tafsir=more)


_whole = threading.Lock()


def linked_data(key, kind):
    """One record as BIBFRAME, or the whole catalogue as a zip"""
    from . import bibframe
    if kind == "zip":
        f = ROOT / "cache/catalogue-bibframe.zip"
        from .catalog import PICS
        new = max(x.stat().st_mtime for x in (PICS / "all_manuscripts.jsonl", ROOT / "data/links.db", ROOT / "reader/bibframe.py", *(ROOT / "data/authority").glob("*.*")) if x.exists())
        with _whole:
            if not f.exists() or f.stat().st_mtime < new:
                bibframe.whole(f.with_suffix(".part"))
                f.with_suffix(".part").replace(f)
        return f.read_bytes(), "application/zip", f.name
    if kind not in bibframe.KINDS:
        raise ValueError("Choose Turtle, JSON-LD or RDF/XML.")
    ms = ms_of(key)
    r = next(bibframe.rows({ms}), None)
    if not r:
        raise ValueError("This page is not in the catalogue yet, so there is no record to export.")
    f, mime = bibframe.WRITE[kind]
    return f([bibframe.record(r, bibframe.found(ms))]).encode("utf-8"), mime + "; charset=utf-8", re.sub(r"[^\w\-.]+", "_", CAT[known(key)]["call"] or ms) + "." + kind


WISE = ROOT / "data/about.json"
_wise = threading.Lock()


def about_events(d):
    """The language model's summary of a page; kept, so that the second look costs nothing"""
    from . import ask, wise
    k, lang = known(d["key"]), "en" if d.get("lang") == "en" else "ar"
    L = [(l["n"], l.get("fixed") or l["text"]) for l in read(k)["lines"] if l.get("fixed") or l["text"] and l["conf"] >= .55]
    if sum(len(t.split()) for _, t in L) < 25:
        yield dict(about=dict(few=True, topic="", summary="", points=[]))
        return
    mark = hashlib.sha1((wise.ASK[lang] + "3" + json.dumps(L, ensure_ascii=False)).encode()).hexdigest()[:16]
    with _wise:
        kept = json.loads(WISE.read_text(encoding="utf-8")) if WISE.exists() else {}
    if kept.get(f"{k}|{lang}", {}).get("mark") == mark and not d.get("again"):
        yield dict(about=kept[f"{k}|{lang}"]["about"])
        return
    with Talking() as t:
        for e in wise.about(L, lang, gpu=t.ours or ask.loaded() or _spare() >= 5600, title="" if k.startswith("up_") else CAT[k]["title"]):
            if e.get("about", {}).get("summary"):
                with _wise:
                    kept = json.loads(WISE.read_text(encoding="utf-8")) if WISE.exists() else {}
                    kept[f"{k}|{lang}"] = dict(mark=mark, about=e["about"])
                    part = WISE.with_suffix(".part")
                    part.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
                    part.replace(WISE)
            yield e


def found(key, whole=False, page=None):
    """Verses, dates and notes on a page, or on every read page of its manuscript."""
    from . import finds
    c = finds.store()
    if not whole:
        f = finds.look((page or read(known(key)))["lines"])
        c.execute("insert or replace into page(page,stamp,verses,dates,notes,found,sayings) values(?,?,?,?,?,?,?)", finds.keep(key, index.connect().execute("select model from page where page=?", (key,)).fetchone()[0], f))
        c.commit()
        return f
    leaves = sorted(teach.group(known(key))[1])
    out, waiting = [], 0
    for i, k in enumerate(leaves, 1):
        r = c.execute("select found from page where page=?", (k,)).fetchone()
        waiting += not r
        if r and any((f := json.loads(r[0])).values()):
            out.append(dict(f, key=k, p=i))
    return dict(pages=out, waiting=waiting)


def discovered(what, q):
    """The collection as a whole: its years, its people, its families of works; and the calendar and letter-number tools."""
    from . import discover as d
    d.ONLY = CAT
    if what == "":
        return d.overview(CAT)
    if what == "between":
        L = d.between(int(q["a"]), int(q["b"]), CAT)
        return dict(n=len(L), pages=[brief(i) for i in L[:300]])
    if what == "people":
        return d.people(q.get("q", ""), q.get("role", ""))
    if what == "person":
        p = d.person(q["id"], CAT)
        return dict(p, roles={r: [brief(i) for i in v] for r, v in p["roles"].items() if v})
    if what == "works":
        return d.works(q.get("q", ""))
    if what == "work":
        w = d.work(q["id"], CAT)
        for L in w["links"].values():
            for g in L:
                g["pages"] = [brief(i) for i in g.pop("ids")[:40]]
        return dict(w, copies=[brief(i) for i in w["copies"]])
    if what == "abjad":
        return d.abjad(q.get("q", "")[:300])
    if what == "year":
        y = int(q["y"])
        if not 1 <= y <= 2200:
            raise ValueError("Write a year between 1 and 2200.")
        return dict(years=d.year(y, "ce" not in q))
    raise ValueError("Not found")


def found_table(key):
    import csv
    import io
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["page", "what", "value", "words on the page"])
    for g in found(key, True)["pages"]:
        for v in g["verses"]:
            w.writerow([g["key"], "Quran", f'{v["name"]} {v["sura"]}:{v["verse"]}' + (f'-{v["to"]}' if v["to"] > v["verse"] else ""), v["said"]])
        for v in g.get("sayings", []):
            w.writerow([g["key"], "hadith", v["book"]["ar"] + (f' {v["volume"]}/{v["page"]}' if v["page"] else ""), v["said"]])
        for d in g["dates"]:
            w.writerow([g["key"], "date", f'{d["year"]} AH ({d["ce"]})', d["said"]])
        for n in g["notes"]:
            w.writerow([g["key"], n["kind"], "", n["said"]])
    return ("\ufeff" + f.getvalue()).encode("utf-8")


def context(key):
    """What surrounds a page: catalogue notes, the printed book, and related manuscripts."""
    r = CAT[key]
    name, ids = library.same_copyist(r["id"])
    return dict(work=[dict(brief(k), why=w) for k, w in library.same_work(key, CAT)], copyist=name, copied=[brief(i) for i in ids if i in CAT][:24], details=library.details(r["id"]), books=library.books_on(key),
                same=[dict(**brief(p), shared=n) for p, n in library.same_text(key) if p in CAT],
                hands=[dict(**brief(p), sure=v) for p, v in library.same_hand(key) if p in CAT])


def patch(key, box):
    """A small picture of one object, kept for next time."""
    f = ROOT / "cache/patches" / f"{key}-{'-'.join(map(str, box))}.jpg"
    if key not in CAT:
        raise ValueError("That page is not in the collection")
    if not f.exists():
        from .core import open_page
        d, b = page_lines(key), io.BytesIO()
        im = open_page(CAT[key]["file"])
        k = im.width / d["size"][0]
        m = .08 * max(box[2] - box[0], box[3] - box[1])
        c = im.crop([round(v) for v in ((box[0] - m) * k, (box[1] - m) * k, (box[2] + m) * k, (box[3] + m) * k)])
        c.thumbnail((260, 260))
        f.parent.mkdir(parents=True, exist_ok=True)
        c.convert("RGB").save(b, "JPEG", quality=85)
        f.write_bytes(b.getvalue())
    return f.read_bytes()


def line_picture(key, n):
    raw = page_crops(key)[1]
    return raw[n]


def export(key, kind):
    p = read(key)
    name = re.sub(r"[^\w\-.]+", "_", p["call"] or key)
    if kind == "txt":
        return ("\ufeff" + library.as_text(p)).encode("utf-8"), "text/plain; charset=utf-8", name + ".txt"
    if kind == "docx":
        return library.as_word(p), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", name + ".docx"
    if kind == "xml":
        from pathlib import Path
        return library.as_page_xml(p, Path(CAT[key]["file"]).name).encode("utf-8"), "application/xml", name + ".xml"
    raise ValueError("Unknown kind of file")


def add_picture(name, im, ext, body):
    key = f"up_{int(time.time())}_{name}"
    while key in CAT:
        key += "x"
    UP.mkdir(parents=True, exist_ok=True)
    f = UP / f"{key}.{ext}"
    if body is None:
        im.save(f, quality=92)
    else:
        f.write_bytes(body)
    CAT[key] = dict(id=key, call=name, file=str(f), title=name, author="", date="", opening=[], script=None, lines=None,
                    split="train", skel=skeleton(name).lower())
    return key


def open_file(name, body):
    """-> (name, kind, number of pages, a way to make them one by one)"""
    name = re.sub(r"[^\w\-]+", "_", name.rsplit(".", 1)[0])[:60] or "page"
    if body[:5] == b"%PDF-":
        import pypdfium2
        from .shelf import pdf_lock
        try:
            with pdf_lock:
                pdf = pypdfium2.PdfDocument(body)
                count = len(pdf)
        except pypdfium2.PdfiumError:
            raise ValueError("This PDF is damaged or locked with a password.")
        if count > 600:
            raise ValueError("That PDF has more than 600 pages. Split it first.")
        if not count:
            raise ValueError("This PDF has no pages.")

        def pages():
            for i in range(count):
                with pdf_lock:
                    pg = pdf[i]
                    w, h = pg.get_size()
                    im = pg.render(scale=min(6, 2600 / max(w, h))).to_pil().convert("RGB")
                    pg.close()
                yield add_picture(f"{name}_{i + 1:03d}", im, "jpg", None)
        return name, "pdf", count, pages
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(body))
    except Exception:
        raise ValueError("Please choose a JPG, PNG, TIFF or WebP picture, or a PDF")
    ext = {"JPEG": "jpg", "PNG": "png", "TIFF": "tif", "WEBP": "webp"}.get(im.format)
    if not ext:
        raise ValueError("Please choose a JPG, PNG, TIFF or WebP picture, or a PDF")
    return name, "picture", 1, lambda: iter([add_picture(name, im, ext, body)])


def upload(name, body):
    """A picture, or every page of a PDF, all at once."""
    return list(open_file(name, body)[3]())


def receive(name, body):
    """The same, handed to the queue that also reads the pages."""
    n, kind, total, make = open_file(name, body)
    return intake.add(name[:120], total, make, kind)


def unfinished():
    """Added pages that a shutdown left unread go back in the queue."""
    c = index.connect()
    got = {k for k, in c.execute("select page from page where page like 'up~_%' escape '~'")}
    for name, K in added_files().items():
        rest = [k for k in K if k not in got]
        if rest:
            intake.add(name, len(K), None, "pdf" if len(K) > 1 else "picture", rest, [k for k in K if k in got], late=True)


def strip(key, n):
    """A line as it looks on the page, in colour, kept for next time."""
    f = ROOT / "cache/strips" / f"{known(key)}-{int(n)}.jpg"
    if not f.exists():
        from .core import open_page
        d, b = page_lines(key), io.BytesIO()
        im = open_page(CAT[key]["file"])
        k, P, B = im.width / d["size"][0], d["lines"][n]["poly"], d["lines"][n]["base"]
        x0, x1 = min(p[0] for p in B), max(p[0] for p in B)
        y0, y1 = sorted(p[1] for p in P)[len(P) // 8], sorted(p[1] for p in P)[-1 - len(P) // 8]
        m = .12 * (y1 - y0)
        c = im.crop([round(v * k) for v in (x0, y0 - m, x1, y1 + m)]).convert("RGB")
        c = c.resize((max(1, round(c.width * 208 / c.height)), 208))
        f.parent.mkdir(parents=True, exist_ok=True)
        c.save(b, "JPEG", quality=88)
        f.write_bytes(b.getvalue())
    return f.read_bytes()


def showcase(n=8):
    """A few clearly read lines for the front page."""
    import random
    L = [l for l in library.corpus()["lines"] if l[3] > .95 and 30 <= len(l[2]) <= 62 and not re.search(r"\d", l[2]) and l[0] in CAT and not l[0].startswith("up_")]
    c, out = index.connect(), []
    for p, k, t, _ in random.sample(L, min(n * 3, len(L))):
        ch = c.execute("select chars from line where page=? and n=?", (p, k)).fetchone()
        poly = page_lines(p)["lines"][k]["base"]
        if max(y for _, y in poly) - min(y for _, y in poly) < .04 * (poly[-1][0] - poly[0][0] or 1):      # level lines show best
            out.append(dict(**brief(p), n=k, text=t, chars=json.loads(ch[0])))
    return out[:n]


def overview():
    s = status()
    f, scripts = library.facts(), {}
    for r in CAT.values():
        scripts[r["script"] or "unknown"] = scripts.get(r["script"] or "unknown", 0) + 1
    from . import two
    s.update(two=two.scores(), way=way(), scripts=scripts, stamped=sum(1 for x in f.values() if x["stamp"]), decorated=sum(1 for x in f.values() if x["decoration"]),
             red=sum(1 for x in f.values() if x["red"]), looked=len(f), identified=len(library.matched()), recent=[
                 dict(r, call=CAT[r["key"]]["call"]) for r in library.recent() if r["key"] in CAT])
    return s


def nights():
    """Starts reader.night when nobody is working, nothing else runs and there is something new to learn."""
    while True:
        time.sleep(300)
        try:
            if night.due(time.time() - _m.get("used", time.time())) and not background() and not (job["p"] and job["p"].poll() is None):
                subprocess.Popen([sys.executable, str(ROOT / "tools/detached.py"), "start", "night", "reader.night"], cwd=ROOT, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, creationflags=QUIET)
        except (OSError, ValueError) as e:
            print("night:", e, flush=True)


def background():
    """The step of a job started with tools/detached.py that is still running, if any. Heavier jobs first."""
    found = []
    for f in sorted((ROOT / "runs").glob("*.state.json")):
        try:
            s = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if runs(s["me"]) and not s["step"].startswith("wait:"):
            found.append(s["step"].split())
    return min(found, key=lambda s: s[0] in ("reader.objects", "reader.shelf", "reader.ask", "reader.finds", "reader.translate", "tools.fetch"), default=None)


def start(what, minutes=60):
    if (background() or ["reader.objects"])[0] not in ("reader.objects", "reader.shelf", "reader.ask"):
        raise ValueError("The long training run is still working. Your corrections are saved; teach again when it has finished.")
    if job["p"] and job["p"].poll() is None:
        raise ValueError("Already working on something. Wait for it to finish.")
    args = {"train": ["reader.train", "--minutes", str(min(600, max(5, float(minutes))))],
            "label": ["reader.harvest", "label"], "index": ["reader.index"]}.get(what)
    if not args:
        raise ValueError("Unknown job")
    log = ROOT / "runs" / f"app-{what}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    job.update(what=what, log=log, p=subprocess.Popen([sys.executable, "-X", "utf8", "-u", "-m", *args], cwd=ROOT,
                                                       stdout=open(log, "w", encoding="utf-8"), stderr=subprocess.STDOUT))


def status():
    c = index.connect()
    hist = []
    runs = sorted(ROOT.glob("runs/*/history.json"))
    for f in runs[::-1]:
        h = json.loads(f.read_text(encoding="utf-8"))
        if h and "mine" in h[0]:                                   # skip trial runs on other people's pages
            hist = h
            break
    tail = []
    if job["log"]:
        tail = [l for l in job["log"].read_text(encoding="utf-8", errors="replace").splitlines() if "min" in l or "Error" in l][-4:]
    test = ROOT / "runs/test.json"
    bg = background()
    kind = "" if not bg else {"reader.train": "train", "reader.index": "index", "reader.objects": "objects", "reader.books": "books", "reader.shelf": "shelf", "reader.ask": "ask", "reader.careful": "careful"}.get(bg[0], "label" if bg[0] == "reader.harvest" else "plan")
    return dict(job=job["what"] if job["p"] and job["p"].poll() is None else kind, failed=bool(job["p"] and job["p"].poll()),
                log=tail, history=hist, corrections=len(corrections()), pages=len(CAT),
                indexed=c.execute("select count(*) from page").fetchone()[0],
                matched=sum(1 for _ in open(PACK / "matched.jsonl", encoding="utf-8")) if (PACK / "matched.jsonl").exists() else 0,
                mine=sum(1 for _ in open(PACK / "mine.jsonl", encoding="utf-8")) if (PACK / "mine.jsonl").exists() else 0,
                test=json.loads(test.read_text(encoding="utf-8")) if test.exists() else None)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, body, kind="application/json; charset=utf-8", code=200, cache="no-store", name=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", f"{FRAMES} {moon.trial() or ''}".strip())
        self.for_moon()
        if name:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name))
        self.end_headers()
        self.wfile.write(body)

    def stream(self, events):
        """One JSON line per event, sent as it comes."""
        first = next(events)                                         # an early problem is still a normal error
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.for_moon()
        self.end_headers()
        self.close_connection = True
        put = lambda e: (self.wfile.write(json.dumps(e, ensure_ascii=False).encode() + b"\n"), self.wfile.flush())
        put(first)
        try:
            for e in events:
                put(e)
        except (ConnectionError, BrokenPipeError):
            events.close()
        except Exception as e:
            put(dict(error=f"{e}" or type(e).__name__))

    def ok_host(self):
        """Only this computer's own page may talk to the app; Moon's own pages may use the addresses under /moon/."""
        host = (self.headers.get("Host") or "").split(":")[0]
        org = self.headers.get("Origin")
        return host in ("localhost", "127.0.0.1") and (not org or urllib.parse.urlparse(org).hostname in ("localhost", "127.0.0.1") or moon.may(org, self.path))

    def for_moon(self):
        """Lets a page of Moon read an answer from /moon/; a browser keeps it from every other site"""
        org = self.headers.get("Origin")
        if org and self.path.startswith("/moon/") and H.ok_host(self):
            self.send_header("Access-Control-Allow-Origin", org)
            self.send_header("Vary", "Origin")

    def do_OPTIONS(self):
        """What a browser asks before it lets Moon send something here"""
        ok = self.path.startswith("/moon/") and self.headers.get("Origin") and self.ok_host()
        self.send_response(204 if ok else 403)
        if ok:
            self.for_moon()
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def run(self, fn):
        try:
            if not self.ok_host():
                return self.out(dict(error="Not allowed"), code=403)
            fn()
        except (ConnectionError, BrokenPipeError):
            pass
        except Exception as e:
            self.out(dict(error=f"{e}" or type(e).__name__), code=400)

    def do_GET(self):
        if not self.path.startswith(("/api/status", "/api/jobs")):
            _m["used"] = time.time()
        self.run(self.get)

    def do_POST(self):
        _m["used"] = time.time()
        self.run(self.post)

    def get(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/":
            return self.out((APP / "index.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/search":
            return self.out(search(q.get("q", ""), q.get("script", ""), q.get("has", "")))
        if u.path == "/api/context":
            return self.out(context(q["key"]))
        if u.path == "/api/finds":
            return self.out(found(q["key"], bool(q.get("all"))))
        if u.path == "/api/both":
            return self.out(both(q["key"]))
        if u.path.startswith("/moon/") and moon.get(self, u.path, q):
            return
        if u.path == "/api/links":
            return self.out(web(q["key"]))
        if u.path == "/api/links/share":
            return self.out(web_share(q["kind"], q["what"], q["key"]))
        if u.path == "/bibframe":
            body, mime, name = linked_data(q.get("key"), q["kind"])
            return self.out(body, mime, name=name)
        if u.path == "/api/wise":
            return self.out(wise_facts(q["key"]))
        if u.path == "/api/meaning":
            from . import lexicon
            return self.out(lexicon.look(q["w"][:60]))
        if u.path.startswith("/api/discover"):
            return self.out(discovered(u.path[13:].strip("/"), q))
        if u.path == "/finds.csv":
            return self.out(found_table(q["key"]), "text/csv; charset=utf-8", name="found-in-the-manuscript.csv")
        if u.path == "/api/compare":
            from . import compare
            return self.out(compare.run(read(known(q["a"])), read(known(q["b"]))))
        if u.path == "/api/check":
            L, done, of = night.daily(CAT)
            more = "more" in q or not L
            return self.out(dict(done=done, of=of, daily=not more, lines=[dict(**brief(x["key"]), **{k: v for k, v in x.items() if k != "key"}) for x in (library.worth_checking(CAT) if more else L)]))
        if u.path == "/api/teach":
            t = teach.progress(CAT)
            return self.out(dict(t, night=dict(night.state(), waiting=night.waiting(), enough=night.ENOUGH), need=[dict(brief(x["key"]), lines=x["lines"], sure=x["sure"]) for x in t["need"]]))
        if u.path == "/api/memory":
            P = memory.places()
            return self.out(dict(learned=[dict(r, call=CAT[r["at"][0]]["call"]) for r in memory.learned()[:200] if r["at"][0] in CAT], found=len(P),
                                 cards=[dict(brief(p["page"]), **{k: v for k, v in p.items() if k not in ("page", "line", "frm")}, line=p["line"]) for p in P[:60] if p["page"] in CAT]))
        if u.path == "/api/alphabet":
            from . import letters
            if "c" in q or "g" in q:
                L = letters.under(q["c"]) if "c" in q else letters.group(q["g"])
                return self.out(dict(items=[dict(x, key=x["page"], call=CAT[x["page"]]["call"]) for x in L if x["page"] in CAT]))
            return self.out(dict(letters.alphabet(), busy=gathering()))
        if u.path == "/api/tips":
            k, fix = known(q["key"]), corrections(q["key"])
            T = {n: memory.suggest(k, n, memory.placed(json.loads(ch), t, fix.get((k, n)))) for n, t, ch in index.connect().execute("select n,text,chars from line where page=?", (k,))}
            return self.out(dict(tips={n: t for n, t in T.items() if t}))
        if u.path == "/api/words":
            return self.out(words_to_tap(skip=set(q.get("skip", "").split("|"))))
        if u.path == "/api/letters":
            return self.out(dict(forms=teach.forms(known(q["key"])), widths=[l["w"] for l in page_lines(q["key"])["lines"]]))
        if u.path == "/api/choices":
            k, n = known(q["key"]), int(q["n"])
            t = index.connect().execute("select text from line where page=? and n=?", (k, n)).fetchone()
            with gpu:
                return self.out(dict(choices=[c for c, _ in teach.choices(reader_for(k), page_crops(k)[2][n], corrections(k).get((k, n)) or t[0], int(q["i"]), 6)]))
        if u.path == "/api/stamps":
            return self.out(dict(stamps=[dict(x, call=CAT[x["key"]]["call"]) for x in library.stamps(CAT)]))
        if u.path == "/api/overview":
            return self.out(overview())
        if re.fullmatch(r"/(\w+\.(js|css|png)|fonts/[\w-]+\.(woff2|ttf)|(paper|art)/\w+\.jpg)", u.path) and (APP / u.path[1:]).is_file():
            kind = {"js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "woff2": "font/woff2", "ttf": "font/ttf", "jpg": "image/jpeg", "png": "image/png"}[u.path.rsplit(".", 1)[1]]
            return self.out((APP / u.path[1:]).read_bytes(), kind, cache="max-age=604800" if kind[:4] == "font" or kind == "image/jpeg" else "no-store")
        if u.path == "/api/scribes":
            from . import scribe
            return self.out(dict(hands=scribe.hands()))
        if u.path == "/api/count":
            if q.get("books"):
                from . import shelf
                n = shelf.sqlite3.connect(shelf.DB, timeout=30).execute("select count(*) from page").fetchone()[0]
            else:
                n = index.connect().execute("select count(*) from page").fetchone()[0]
            return self.out(dict(n=n))
        if u.path == "/api/suggest":
            return self.out(dict(questions=suggest()))
        if u.path == "/api/inside":
            from . import shelf
            lines, n = shelf.look(q.get("q", ""), 40)
            return self.out(dict(lines=lines, pages=n))
        if u.path == "/api/showcase":
            return self.out(dict(lines=showcase()))
        if u.path == "/line":
            return self.out(line_picture(q["key"], int(q["n"])), "image/jpeg", cache="max-age=86400")
        if u.path == "/strip":
            return self.out(strip(q["key"], int(q["n"])), "image/jpeg", cache="max-age=86400")
        if u.path == "/patch":
            return self.out(patch(q["key"], [int(v) for v in q["box"].split(",")]), "image/jpeg", cache="max-age=86400")
        if u.path == "/export":
            body, kind, name = export(q["key"], q["kind"])
            return self.out(body, kind, name=name)
        if u.path == "/collection.csv":
            return self.out(library.as_table(CAT), "text/csv; charset=utf-8", name="manuscripts.csv")
        if u.path == "/api/read":
            return self.out(read(q["key"]))
        if u.path == "/api/map":
            from . import shapes
            r = read(q["key"])
            return self.out(shapes.get(q["key"], CAT[q["key"]]["file"], r["size"], map_lines(r), r["objects"], r["model"]))
        if u.path == "/api/library":
            from . import shelf
            return self.out(shelf.listing(q.get("kind", ""), q.get("q", "")))
        if u.path == "/api/page":
            from . import shelf
            return self.out(shelf.read_page(int(q["doc"]), int(q.get("p", 1))))
        if u.path == "/api/mybooks":
            from . import shelf
            k = q["key"]
            b = library.books_on(k)
            L = [x for x in b[0]["lines"].values()] if b and b[0]["share"] >= .2 else [
                t for t, in index.connect().execute("select text from line where page=? and conf>.75", (k,))]
            return self.out(dict(books=shelf.own_books(L)))
        if u.path == "/api/manuscripts":
            from . import shelf
            return self.out(dict(pages=[dict(**brief(x["key"]), text=x["text"]) for x in shelf.own_manuscripts(int(q["doc"]), int(q["p"])) if x["key"] in CAT]))
        if u.path == "/bookimage":
            from . import shelf
            f = io.BytesIO()
            w = min(2200, max(80, int(q.get("w", 1500))))
            shelf.picture(int(q["doc"]), int(q.get("p", 1)), w).save(f, "JPEG", quality=86)
            return self.out(f.getvalue(), "image/jpeg", cache="max-age=86400")
        if u.path == "/api/share":
            return self.out(outside.state())
        if u.path == "/api/called":
            return self.out(dict(name=called()))
        if u.path == "/api/jobs":
            return self.out(dict(jobs=intake.show()))
        if u.path == "/api/status":
            return self.out(status())
        if u.path == "/thumb":
            from PIL import Image, ImageOps
            t = ROOT / "cache/thumbs" / f"{q['key']}.jpg"
            if q["key"] in CAT and not t.exists():
                t.parent.mkdir(parents=True, exist_ok=True)
                im = Image.open(CAT[q["key"]]["file"])
                im.draft("RGB", (300, 300))
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((220, 220))
                im.save(t, "JPEG", quality=85)
            return self.out(t.read_bytes() if q["key"] in CAT else b"", "image/jpeg", cache="max-age=86400")
        if u.path == "/image":
            from .core import open_page
            f = io.BytesIO()
            open_page(CAT[q["key"]]["file"]).save(f, "JPEG", quality=88)
            return self.out(f.getvalue(), "image/jpeg", cache="max-age=86400")
        self.out(dict(error="Not found"), code=404)

    def post(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 400_000_000:
            raise ValueError("That file is too large (400 MB at most)")
        body = self.rfile.read(n)
        u = urllib.parse.urlparse(self.path)
        if u.path.startswith("/moon/") and moon.post(self, u.path, dict(urllib.parse.parse_qsl(u.query)), body):
            return
        if u.path == "/api/upload":
            return self.out(dict(id=receive(dict(urllib.parse.parse_qsl(u.query)).get("name", "page"), body)["id"]))
        if u.path == "/api/lessons":
            return self.out(add_lessons(dict(urllib.parse.parse_qsl(u.query)).get("name", "lessons"), body))
        d = json.loads(body or b"{}")
        if u.path == "/api/hand":
            return self.stream(hand_events(d))
        if u.path == "/api/paste":
            return self.out(paste(d["key"], str(d["text"])))
        if u.path == "/api/line":
            return self.out(dict(n=new_line(d["key"], d["points"])))
        if u.path == "/api/accept":
            for x in d["lines"]:
                if x["text"].strip():
                    correct(d["key"], int(x["n"]), x["text"])
            return self.out(dict(saved=len(d["lines"])))
        if u.path == "/api/word":
            return self.out(put_word(d))
        if u.path == "/api/letter":
            return self.out(put_letters(d))
        if u.path == "/api/gather":
            if not gathering():
                _g["p"] = subprocess.Popen([sys.executable, "-X", "utf8", "-W", "ignore", "-m", "reader.letters"], cwd=ROOT, stdout=open(ROOT / "runs/letters.log", "w"), stderr=subprocess.STDOUT, creationflags=QUIET)
            return self.out(dict(ok=True))
        if u.path == "/api/refuse":
            memory.refuse(str(d["was"]), str(d["now"]), known(d["key"]) if d.get("key") else None, int(d["n"]) if d.get("key") else None)
            return self.out(dict(ok=True))
        if u.path == "/api/hide":
            teach.hide_line(known(d["key"]), int(d["n"]), d.get("hidden", True))
            return self.out(dict(ok=True))
        if u.path == "/api/stopjob":
            return self.out(dict(ok=intake.stop(str(d.get("id")))))
        if u.path == "/api/careful":
            k = known(d["key"])
            AHEAD.read(k, CAT[k]["file"], True, how="careful")
            found(k)
            return self.out(read(k))
        if u.path == "/api/share":
            what = d.get("do")
            if what == "token":
                outside.set_token(str(d["token"]))
            elif what == "switch":
                outside.switch(d["on"])
            elif what == "fresh":
                outside.restart()
            elif what == "send":
                outside.send_link()
            elif what == "hook":
                outside.set_hook(str(d["hook"]))
            elif what == "unhook":
                outside.keep(hook=None)
            elif what == "forget":
                outside.forget()
            return self.out(outside.state())
        if u.path == "/api/name":
            return self.out(dict(name=rename(str(d["name"]))))
        if u.path == "/api/night":
            night.put(on=bool(d["on"]))
            return self.out(dict(ok=True))
        if u.path == "/api/way":
            set_way(d.get("way"))
            return self.out(dict(ok=True, way=d["way"]))
        if u.path == "/api/warm":
            threading.Thread(target=warm_model, daemon=True).start()
            return self.out(dict(ok=True))
        if u.path == "/api/voice":
            b = voice_of(d)
            return self.out(b, "audio/mpeg") if isinstance(b, bytes) else self.out(b)
        if u.path == "/api/scribe":
            from . import scribe
            a = str(d["text"])[:20000], d.get("script", "naskh"), int(d.get("seed", 0))
            if not d.get("real"):
                return self.out(scribe.write(*a))
            from . import quiet
            with gpu:                                                # what nobody wrote is joined from letters
                quiet.please(30)
                return self.out(scribe.write(*a, rec=models()[1]))
        if u.path == "/api/broadcast":
            return self.stream(broadcast_events(d))
        if u.path == "/api/about":
            return self.stream(about_events(d))
        if u.path == "/api/translate":
            return self.stream(translate_events(d))
        if u.path in ("/api/ask", "/api/picture"):
            return self.stream(ask_events(d) if u.path == "/api/ask" else ask_picture(d))
        if u.path == "/api/correct":
            if not d["text"].strip():
                raise ValueError("Type the text of this line first.")
            correct(d["key"], int(d["n"]), d["text"])
            return self.out(dict(ok=True, line=line_now(d["key"], int(d["n"]))))
        elif u.path == "/api/undo":
            correct(d["key"], int(d["n"]), "")
        elif u.path == "/api/skip":
            library.skip(d["key"], int(d["n"]))
        elif u.path == "/api/verdict":
            library.verdict(d["key"], d["box"], d["kind"])
        elif u.path == "/api/start":
            start(d["what"], d.get("minutes", 60))
        else:
            return self.out(dict(error="Not found"), code=404)
        self.out(dict(ok=True))


class Door(H):
    """The same app for someone who came through the private link. See reader/outside.py."""
    timeout = 120

    def ok_host(self):
        h = self.headers
        return outside.admit(self.path, h.get("Host") or "", h.get("Origin"), h.get("Cookie")) == "in"

    def come(self, then):
        h = self.headers
        a = outside.admit(self.path, h.get("Host") or "", h.get("Origin"), h.get("Cookie"))
        if a == "in":
            outside.used()
            return then()
        self.close_connection = True
        self.send_response(303 if a == "enter" else 404)
        if a == "enter":                                             # the browser keeps the page asked for after the # by itself
            self.send_header("Set-Cookie", f"mr={outside.now['key']}; Path=/; HttpOnly; Secure; {'SameSite=None; Partitioned' if outside.CLOUD else 'SameSite=Lax'}; Max-Age=2592000")      # online it also opens inside mooon.site/man
            self.send_header("Location", "/")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self.come(super().do_GET)

    def do_POST(self):
        self.come(super().do_POST)


NAME = ROOT / "data/name.txt"


def called():
    """What the owner calls this project; empty until it has a name"""
    try:
        return NAME.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def rename(n):
    NAME.write_text(re.sub(r"\s+", " ", n).strip()[:60], encoding="utf-8")
    return called()


if __name__ == "__main__":
    print(f"Ready: http://localhost:{PORT}", flush=True)

    def warm():
        """Load what searches need before the first one."""
        from . import ask, shelf
        for f in (library.corpus, lambda: shelf.look("بسم الله"), lambda: library.same_copyist(""), lambda: teach.one_word_short(CAT, fresh=True), ask.wake):
            try:
                f()
            except Exception as e:
                print("not ready yet:", e, flush=True)
    def read_added(k):
        got = read(k, False)
        try:
            found(k, page=got)
        except (KeyError, ValueError, OSError):
            pass                                                    # the reading matters more than what is found in it
        return got

    intake._hands.update(read=read_added, drop=lambda K: AHEAD.drop(K),
                         soon=lambda K: [AHEAD.ask(k, CAT[k]["file"]) for k in (K if fast() else K[:1]) if not index.connect().execute("select 1 from page where page=?", (k,)).fetchone()])
    unfinished()
    threading.Thread(target=warm, daemon=True).start()
    _m["used"] = time.time()
    threading.Thread(target=nights, daemon=True).start()
    def first_lines(k):
        return [t for t, in index.connect().execute("select text from line where page=? and length(text)>5 order by n", (k,))]

    outside._hands.update(receive=receive, show=intake.show, lines=first_lines, name=called)
    if outside.CLOUD:
        threading.Thread(target=outside.busy, daemon=True).start()
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0" if outside.CLOUD and not WINDOWS else "127.0.0.1", outside.DOOR), Door).serve_forever, daemon=True).start()
    outside.restart()
    subprocess.Popen([sys.executable, str(ROOT / "tools/detached.py"), "resume"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=QUIET)      # work cut off by a power cut goes on; finished or stopped work does not
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()

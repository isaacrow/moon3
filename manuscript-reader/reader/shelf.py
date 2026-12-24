"""The library of printed books, journals and cuttings, next to the manuscripts.

python -m reader.shelf build      take in the PDF project's files and stored text (safe to repeat; only new files are read)
python -m reader.shelf index      cut everything (books, manuscripts, catalogue) into passages for questions

The PDF project's folder is only read. Its files stay where they are.
"""
from . import DOCS, ROOT, here
import argparse
import collections
import json
import os
import random
import re
import sqlite3
import threading
import time
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .text import FOLD, MARKS, skeleton

DB = ROOT / "data/shelf.db"
FIND = ROOT / "data/passages.db"
WORDS = ROOT / "data/words.json"
CONF = ROOT / "data/library.json"                                    # which folders to read
OLD = DOCS.parent                                                    # beside the documents, the text an earlier program read
KINDS = dict(books="Books", journals="Journals", newspaper_articles="Newspaper cuttings", newspapers="Newspapers", manuscripts="Manuscripts",
             documents="Documents", official_documents="Official documents", maps="Maps", coins="Coins", stamps="Postage stamps",
             artwork="Artwork", audiovisual="Audio and video", childrens_culture="Children's books", museum_materials="Museum pieces",
             research_papers="Research papers", theses_dissertations="Theses")
PICS = {".jpg", ".jpeg", ".png", ".webp"}
WORD = re.compile(r"[^\W\d_]+")
pdf_lock = threading.Lock()                                          # pdfium is not safe across threads


def sources():
    if CONF.exists():
        return json.loads(CONF.read_text(encoding="utf-8"))
    return dict(folders=[str(DOCS)], stored=str(OLD / "db/ocr_cache"))


def connect():
    c = sqlite3.connect(DB, timeout=60)
    c.executescript("""pragma journal_mode=wal;
        create table if not exists doc(id integer primary key, name text unique, title text, kind text, path text, pages int, size int, copy_of int);
        create table if not exists page(doc int, p int, by text, q real, text text, boxes text, primary key(doc,p)) without rowid;""")
    return c


def words(s):
    """Bare word forms, as text.skeleton makes them."""
    return WORD.findall(MARKS.sub("", unicodedata.normalize("NFKC", s)).translate(FOLD))


def title(name):
    s = re.sub(r"\.\w{2,4}$", "", name)
    s = re.sub(r"\s*\(\d+\)$", "", s)
    return re.sub(r"[\s_,]+", " ", s).strip(" -.")


def vocabulary():
    """Bare word forms seen at least three times in a sample of the typed books."""
    if not WORDS.exists():
        from .books import DIR, SRC, _raw
        books = json.loads((DIR / "books.json").read_text(encoding="utf-8"))
        z = zipfile.ZipFile(SRC / "texts.zip")
        n = collections.Counter()
        for b in random.Random(4).sample(books, 700):
            n.update(words(_raw(z, b["file"])[:2_000_000]))
        assert len(n) > 100000, "The typed books could not be read"
        WORDS.write_text(json.dumps([w for w, c in n.items() if c >= 3 and len(w) > 2], ensure_ascii=False), encoding="utf-8")
    return set(json.loads(WORDS.read_text(encoding="utf-8")))


def quality(text, V):
    """Share of the longer words that are real words; None when there is too little Arabic to tell."""
    w = [x for x in words(text) if len(x) > 2 and "\u0600" < x[0] < "\u06ff"]
    return round(sum(x in V for x in w) / len(w), 3) if len(w) >= 8 else None


def tidy(s):
    """Undo presentation forms, and lines stored backwards by some PDF makers."""
    s = unicodedata.normalize("NFKC", s)
    return re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff\u0640]", "", s).strip()


def better_way_round(lines, V):
    a = quality(" ".join(lines), V)
    if a is None or a > .5:
        return lines, a
    back = [l[::-1] for l in lines]
    b = quality(" ".join(back), V)
    return (back, b) if (b or 0) > a + .2 else (lines, a)


def word_order(lines):
    """Some PDFs keep the letters right but the words of a line back to front; the full stops give it away."""
    odd = sum(bool(re.match(r"[.،؛:,!؟]\s?\w", l)) for l in lines)
    if odd < 2 or odd < .12 * len(lines):
        return lines
    out = []
    for l in lines:
        w = re.findall(r"[.،؛:,!؟]+(?=\w)|\S+", l)[::-1]
        out.append(re.sub(r"\s+(?=[.،؛:,!؟](?:\s|$))", "", " ".join(w)))
    return out


def hidden(a):
    """The text a PDF carries inside: page -> (lines, boxes), where it is real text."""
    i, path, pages = a
    import ctypes
    import pypdfium2
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)    # the PC stays usable
    V, out = _vocab(), []
    try:
        d = pypdfium2.PdfDocument(path)
    except Exception:
        return i, out
    for p in pages:
        try:
            g = d[p - 1]
            W, H = g.get_size()
            t = g.get_textpage()
            s, n = t.get_text_range(), t.count_chars()
            lines, boxes, at = [], [], 0
            for l in s.split("\n"):
                x = tidy(l)
                if x:
                    b = [t.get_charbox(k) for k in range(at, min(n, at + len(l.rstrip("\r")))) if s[k] > " "]
                    b = [v for v in b if v[2] > v[0]]
                    if b:
                        q = (min(v[0] for v in b), min(v[1] for v in b), max(v[2] for v in b), max(v[3] for v in b))
                        lines.append(x), boxes.append([round(q[0] / W, 4), round(1 - q[3] / H, 4), round(q[2] / W, 4), round(1 - q[1] / H, 4)])
                at += len(l) + 1
            lines, q = better_way_round(lines, V)
            if q is not None and q >= .6:
                out.append((i, p, "typed", q, "\n".join(word_order(lines)), json.dumps(boxes)))
            t.close(), g.close()
        except Exception:
            continue                                                # this page will be read from its picture
    d.close()
    return i, out


_V = None


def _vocab():
    global _V
    _V = _V or vocabulary()
    return _V


def fill(workers=3):
    """Take the text inside the PDFs for every page that has none yet, or only guessed positions."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    c, t = connect(), time.time()
    done = {}
    for d, p in c.execute("select doc,p from page where by<>'typed' or boxes<>'[]'"):
        done.setdefault(d, set()).add(p)
    todo = []
    for i, path, n in c.execute("select id,path,pages from doc where copy_of is null and pages>0 and path like '%.pdf'").fetchall():
        need = [p for p in range(1, n + 1) if p not in done.get(i, ())]
        todo += [(i, path, need[k:k + 300]) for k in range(0, len(need), 300)]
    print(sum(len(x[2]) for x in todo), "pages to look into", flush=True)
    got = 0
    with ProcessPoolExecutor(workers) as ex:
        for k, f in enumerate(as_completed([ex.submit(hidden, x) for x in todo]), 1):
            rows = f.result()[1]
            c.executemany("insert or replace into page values(?,?,?,?,?,?)", rows)
            c.commit()
            got += len(rows)
            if k % 50 == 0:
                print(f"{k}/{len(todo)} parts, text inside {got} pages {time.time() - t:.0f}s", flush=True)
    print(f"text found inside {got} pages {time.time() - t:.0f}s")


def build():
    src, t, V, c = sources(), time.time(), vocabulary(), connect()
    files = [Path(r) / f for d in src["folders"] for r, _, fs in os.walk(d) for f in fs if Path(f).suffix.lower() in PICS | {".pdf"}]
    have, first = {n for n, in c.execute("select name from doc")}, {}
    for s, i, k in c.execute("select size,id,title from doc where copy_of is null"):
        first[s, k] = i
    tops = [Path(d) for d in src["folders"]]
    for f in sorted(files, key=lambda f: (" (" in f.name, f.name)):
        if f.name in have:
            continue
        have.add(f.name)
        top = next(p for p in tops if p in f.parents)
        sub = f.relative_to(top).parts
        kind = sub[0] if len(sub) > 1 and sub[0] in KINDS else "books"
        s, k = f.stat().st_size, title(f.name)
        i = c.execute("insert into doc(name,title,kind,path,pages,size,copy_of) values(?,?,?,?,0,?,?)", (f.name, k, kind, str(f), s, first.get((s, k)))).lastrowid
        first.setdefault((s, k), i)
    c.commit()
    docs = {n: i for n, i in c.execute("select name,id from doc where copy_of is null")}
    done = {(d, p) for d, p in c.execute("select doc,p from page")}
    todo = []
    for f in os.scandir(src["stored"]) if src.get("stored") and os.path.isdir(src["stored"]) else ():
        m = re.match(r"(.*)_p(\d+)\.json$", f.name)
        if m and m[1] in docs and (docs[m[1]], int(m[2])) not in done:
            todo.append((docs[m[1]], int(m[2]), f.path))
    print(len(docs), "different files,", len(have) - len(docs), "copies set aside,", len(todo), "stored pages to take in", flush=True)

    def one(a):
        d, p, f = a
        try:
            with open(f, encoding="utf-8") as h:
                L = [(tidy(l["text"]), l["bbox"]) for l in json.load(h)]
        except (OSError, ValueError, KeyError):
            return None
        L = [l for l in L if l[0]]
        digital = bool(L) and all(l[1][0] == .05 and l[1][2] == .95 for l in L)
        text, q = better_way_round([l[0] for l in L], V)
        return d, p, "typed" if digital else "old scan", q, "\n".join(text), json.dumps([] if digital else [l[1] for l in L])

    with ThreadPoolExecutor(6) as ex:
        for i in range(0, len(todo), 4000):
            c.executemany("insert or replace into page values(?,?,?,?,?,?)", [r for r in ex.map(one, todo[i:i + 4000]) if r])
            c.commit()
            print(f"{min(i + 4000, len(todo))}/{len(todo)} {time.time() - t:.0f}s", flush=True)
    import pypdfium2
    for i, f in c.execute("select id,path from doc where pages=0").fetchall():
        try:
            n = 1 if Path(f).suffix.lower() in PICS else len(pypdfium2.PdfDocument(f))
        except Exception:                                           # damaged file: keep it listed, without pages
            n = -1
        c.execute("update doc set pages=? where id=?", (n, i))
    c.commit()
    print(f"done {time.time() - t:.0f}s")


def picture(doc, p, width=1500):
    """One page of a library file as a picture."""
    from PIL import Image, ImageOps
    with sqlite3.connect(DB, timeout=30) as c:
        r = c.execute("select path from doc where id=?", (doc,)).fetchone()
    if not r:
        raise ValueError("That book is not in the library")
    r = [here(r[0])]
    if not os.path.exists(r[0]):
        raise ValueError("The file of this book has been moved or deleted")
    if Path(r[0]).suffix.lower() in PICS:
        return ImageOps.exif_transpose(Image.open(r[0])).convert("RGB")
    import pypdfium2
    with pdf_lock:
        d = pypdfium2.PdfDocument(r[0])
        try:
            if not 1 <= p <= len(d):
                raise ValueError("That book has no such page")
            g = d[p - 1]
            return g.render(scale=min(4, width / g.get_width())).to_pil().convert("RGB")
        finally:
            d.close()


# ---------------------------------------------------------------- for the app
def read_page(doc, p):
    c = sqlite3.connect(DB, timeout=30)
    d = c.execute("select title,kind,pages,path from doc where id=?", (doc,)).fetchone()
    if not d or not 1 <= p <= max(1, d[2]):
        raise ValueError("That page is not in the library")
    r = c.execute("select by,q,text,boxes from page where doc=? and p=?", (doc, p)).fetchone()
    im = picture(doc, p, 1500)
    W, H = im.size
    lines = []
    if r and r[2]:
        boxes = json.loads(r[3])
        for n, t in enumerate(r[2].split("\n")):
            b = boxes[n] if n < len(boxes) else None
            lines.append(dict(n=n, text=t, poly=[[b[0] * W, b[1] * H], [b[2] * W, b[1] * H], [b[2] * W, b[3] * H], [b[0] * W, b[3] * H]] if b else None))
    near = [x for x, in c.execute("select p from page where doc=? order by p", (doc,))] if d[2] < 3000 else []
    return dict(book=True, doc=doc, p=p, pages=d[2], title=d[0], kind=KINDS.get(d[1], d[1]), size=[W, H], lines=lines, by=r and r[0], q=r and r[1],
                read=len(near), objects=[])


def listing(kind="", q="", limit=300):
    c = sqlite3.connect(DB, timeout=30)
    got = dict(c.execute("select doc,count(*) from page group by doc"))
    s, out, n = skeleton(q), [], {}
    for i, t, k, pages in c.execute("select id,title,kind,pages from doc where copy_of is null order by title"):
        if s and s not in skeleton(t):
            continue
        n[k] = n.get(k, 0) + 1
        if (not kind or k == kind) and len(out) < limit:
            out.append(dict(id=i, title=t, kind=k, pages=pages, read=got.get(i, 0)))
    return dict(kinds=[[k, KINDS.get(k, k), v] for k, v in sorted(n.items(), key=lambda x: -x[1])], docs=out, total=n.get(kind, 0) if kind else sum(n.values()))


_h = {}
_hl = threading.Lock()


def look(q, limit=60):
    """Words inside the library, even where letters were misread. -> ([dict], pages found in all)"""
    from .books import codes
    from .library import _best
    k = codes(q)[0]
    n = len(k)
    if n < 4 or not DB.exists():
        return [], 0
    with _hl:
        c = sqlite3.connect(DB, timeout=30)
        m = c.execute("select count(*),max(rowid) from doc").fetchone() + c.execute("select count(*) from page").fetchone()
        if _h.get("m") != m and time.time() - _h.get("t", 0) > 300:
            P, at, hay = [], [0], []
            for d, p, t in c.execute("select doc,p,text from page order by doc,p"):
                x = codes(t)[0]
                P.append((d, p)), hay.append(x), at.append(at[-1] + len(x))
            _h.update(m=m, t=time.time(), P=P, at=np.array(at, np.int64), hay=np.concatenate(hay) if hay else np.zeros(0, np.uint8))
        P, at, hay = _h["P"], _h["at"], _h["hay"]
    out, cuts = np.zeros((len(P), 2), np.int64), np.linspace(0, len(P), 25).astype(int)
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda i: _best(k, hay, at[cuts[i]:cuts[i + 1] + 1], out[cuts[i]:cuts[i + 1]]), range(24)))
    ok = np.flatnonzero(out[:, 0] <= (0 if n < 6 else 1 if n < 9 else int(n * .2)))
    ok = ok[np.argsort(out[ok, 0], kind="stable")]
    res, names = [], {}
    for i in ok[:limit]:
        d, p = P[i]
        if d not in names:
            names[d] = c.execute("select title,kind from doc where id=?", (d,)).fetchone()
        t = c.execute("select text from page where doc=? and p=?", (d, p)).fetchone()[0]
        own = codes(t)[1]
        e = int(out[i, 1] - at[i])
        a, b = int(own[max(0, e - n + 1)]), int(own[min(e, len(own) - 1)]) + 1
        ln = t[:a].count("\n")
        res.append(dict(doc=d, p=p, n=ln, title=names[d][0], kind=names[d][1], off=int(out[i, 0]),
                        text=t[max(0, t.rfind(" ", 0, max(0, a - 50))):min(len(t), b + 60)].replace("\n", " ").strip()))
    return res, len(ok)


def _vote(lines, search, most=5):
    """Lines of one page -> other pages that hold at least two of them, or one long one nearly unchanged."""
    from .books import codes
    long = [l for l in dict.fromkeys(lines) if len(codes(l)[0]) >= 22]
    pick = []
    for l in long[::max(1, len(long) // most)][:most]:               # from all over the page; the middle of each line is enough
        k, i = codes(l)
        a = max(0, (len(k) - 38) // 2)
        pick.append(l.encode("utf-16-le")[2 * int(i[a]):2 * int(i[min(len(k), a + 38) - 1]) + 2].decode("utf-16-le", "ignore"))
    got = {}
    for l in pick:
        n = len(codes(l)[0])
        hits, total = search(l)
        if total > 40:                                               # a formula, not this passage
            continue
        for place, off, text in hits:
            g = got.setdefault(place, dict(lines=0, sure=0, text=text))
            g["lines"] += 1
            g["sure"] = max(g["sure"], n * (1 - off / n) ** 3 if n >= 34 else 0)
    ok = [(k, v) for k, v in got.items() if v["lines"] > 1 or v["sure"] >= 24]
    return sorted(ok, key=lambda x: (-x[1]["lines"], -x[1]["sure"]))[:12]


def own_books(lines):
    """Pages of your own library with the same passage as a manuscript page."""
    keep = {}

    def s(l):
        r, n = look(l, 30)
        keep.update({(x["doc"], x["p"]): x for x in r})
        return [((x["doc"], x["p"]), x["off"], x["text"]) for x in r], n
    return [dict(keep[k], lines=v["lines"]) for k, v in _vote(lines, s)]


def own_manuscripts(doc, p):
    """Manuscripts with the same passage as a page of a printed book."""
    from .library import find
    r = connect().execute("select text from page where doc=? and p=?", (doc, p)).fetchone()

    def s(l):
        h, n = find(l, 30)
        return [((k, ln), e, t) for k, ln, t, e, _ in h], n
    out = {}
    for (k, ln), v in _vote(r[0].split("\n") if r else [], lambda l: (lambda h, n: ([((k[0], 0), e, t) for k, e, t in h], n))(*s(l))):
        out[k] = dict(key=k, lines=v["lines"], text=v["text"])
    return list(out.values())


# ---------------------------------------------------------------- passages for questions
AFFIX = re.compile(r"^(?:وال|فال|بال|كال|ولل|لل|ال|[وف](?=\w{4}))|(?:هما|كما|هم|هن|ها|كم|نا|ات|ون|ين|ان|يه|ه|ي)$")


def stem(w):
    """Light stem: common prefixes and one ending off, as long as three letters stay."""
    for _ in range(2):
        s = AFFIX.sub("", w, count=1)
        if len(s) < 3 or s == w:
            break
        w = s
    return w


STOP = {skeleton(x) for x in """من في على عن الى ان أن إن لا ما هو هي هم هذا هذه ذلك تلك الذي التي الذين قد لم لن ثم او أو و يا كل كان كانت يكون بن ابن ابي ابو
 عليه عليها عليهم له لها لهم به بها فيه فيها منه منها اذا إذا كما بين بعد قبل حتى غير الا إلا ماذا كيف هل اين أين متى لماذا كم اي أي ماهي ماهو هنا هناك ايضا
 اذكر اشرح لخص ما قال وقال كتاب""".split()}


def terms(s):
    """What is searched for a text: stems, plus four-letter pieces so that one misread letter does not hide a word."""
    out = []
    for w in words(s):
        if w not in STOP and len(w) > 1:
            out.append("s" + stem(w))
            if len(w) > 4:
                out += ["g" + w[i:i + 4] for i in range(len(w) - 3)]
    return out


def cut(lines, size=700, back=1):
    """Lines -> runs of about 700 characters, overlapping by a line."""
    a = 0
    while a < len(lines):
        b, n = a, 0
        while b < len(lines) and (n < size or b == a):
            n += len(lines[b]) + 1
            b += 1
        if len(lines) - b < 3:
            b = len(lines)
        yield a, b, " ".join(lines[a:b])
        if b >= len(lines):
            break
        a = max(a + 1, b - back)


def index():
    from .catalog import records
    from .harvest import key_of
    from .library import corrections, details
    t = time.time()
    new = FIND.with_suffix(".new")
    new.unlink(missing_ok=True)
    c = sqlite3.connect(new)
    c.executescript("""pragma journal_mode=off; pragma synchronous=off;
        create table passage(id integer primary key, kind text, ref text, p int, a int, b int, q real, text text);
        create virtual table word using fts5(t, content='', tokenize='unicode61');""")
    n = 0

    def add(rows):
        nonlocal n
        for r in rows:
            n += 1
            c.execute("insert into passage values(?,?,?,?,?,?,?,?)", (n, *r))
            c.execute("insert into word(rowid,t) values(?,?)", (n, " ".join(terms(r[-1]))))

    s = connect()
    for d, p, q, text, kind in s.execute("select doc,p,q,text,kind from page join doc on doc.id=doc order by doc,p"):
        if len(text) > 60 and (q is None or q > .25):                 # below that it is noise, not text
            add((kind, str(d), p, a, b, q, x) for a, b, x in cut(text.split("\n")))
        if p == 1 and d % 200 == 0:
            print(n, "passages", f"{time.time() - t:.0f}s", flush=True)
    R, fix, last, L = sqlite3.connect(ROOT / "data/readings.db", timeout=30), corrections(), None, []
    flush = lambda: add(("manuscript", last, 1, L[a][0], L[b - 1][0] + 1, round(sum(v[2] for v in L[a:b]) / (b - a), 3), x) for a, b, x in cut([v[1] for v in L]))
    for k, ln, x, conf in R.execute("select page,n,text,conf from line order by page,n"):
        if k != last:
            if L:
                flush()
            last, L = k, []
        L.append((ln, fix.get((k, ln)) or x, conf))
    if L:
        flush()
    for r in records():
        x = ". ".join(v for _, vs in details(r["id"]) for v in vs)
        if x:
            add([("catalogue", key_of(r, 0), 1, 0, 0, 1., x)])
    c.commit()
    c.execute("insert into word(word) values('optimize')")
    c.commit()
    c.close()
    for k in range(60):
        try:
            os.replace(new, FIND)
            break
        except PermissionError:                                      # someone is searching this very moment
            if k == 59:
                raise
            time.sleep(1)
    print(f"{n} passages {time.time() - t:.0f}s")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["build", "fill", "index"])
    dict(build=build, fill=fill, index=index)[a.parse_args().what]()

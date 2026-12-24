"""Everything the app knows about the collection beyond reading one page: forgiving search, lines worth
checking, corrections with undo and backups, books, links, exports."""
from . import ROOT
import csv
import io
import json
import re
import shutil
import sqlite3
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from xml.sax.saxutils import escape

import numpy as np
from numba import njit

from .books import DB as BOOKDB, DIR as BOOKDIR, codes
from .index import DB as READ
from .pack import PACK
from .text import clean, skeleton

lock = threading.RLock()
_c = {}


# ---------------------------------------------------------------- search that forgives misread letters
@njit(nogil=True, cache=True)
def _best(q, hay, at, out):
    """For each page: fewest errors with which q occurs, and where it ends."""
    n = len(q)
    row = np.zeros(n + 1, np.int32)
    for p in range(len(at) - 1):
        for i in range(n + 1):
            row[i] = i
        best, end = n, -1
        for j in range(at[p], at[p + 1]):
            c, diag = hay[j], row[0]
            for i in range(1, n + 1):
                up = row[i]
                v = diag + (q[i - 1] != c)
                if up + 1 < v:
                    v = up + 1
                if row[i - 1] + 1 < v:
                    v = row[i - 1] + 1
                diag, row[i] = up, v
            if row[n] < best:
                best, end = row[n], j
        out[p, 0], out[p, 1] = best, end


@njit(nogil=True, cache=True)
def _near(q, hay, at, S, D, I, first, last, inside, out):
    """The same, but a slip this reader often makes costs little, and starting or ending inside a word costs a bit."""
    n = len(q)
    row = np.zeros(n + 1, np.float32)
    for p in range(len(at) - 1):
        row[0] = 0
        for i in range(1, n + 1):
            row[i] = row[i - 1] + D[q[i - 1]]
        best, end = 1e9, -1
        for j in range(at[p], at[p + 1]):
            h, diag = hay[j], row[0] + (0 if first[j] else inside)
            for i in range(1, n + 1):
                up = row[i]
                v = diag + S[q[i - 1], h]
                if up + I[h] < v:
                    v = up + I[h]
                if i > 1 and row[i - 1] + D[q[i - 1]] < v:
                    v = row[i - 1] + D[q[i - 1]]
                diag, row[i] = up, v
            e = row[n] + (0 if last[j] else inside)
            if e < best:
                best, end = e, j
        out[p, 0], out[p, 1] = best, end


SLIPS, INSIDE, FAR = ROOT / "models/mine/slips.npz", .4, .18


def slips():
    """What it costs to take one letter for another, to miss one, to add one. Counted by tools/slips.py."""
    if "slips" not in _c:
        try:
            z = np.load(SLIPS)
            _c["slips"] = tuple(z[k].astype(np.float32) for k in "SDI")
        except (OSError, KeyError, ValueError):
            _c["slips"] = (1 - np.eye(32, dtype=np.float32), np.ones(32, np.float32), np.ones(32, np.float32))
    return _c["slips"]


def _edges(t, at):
    """For each letter of a line: does a word start here, does one end here"""
    w = np.cumsum(np.frombuffer(t.encode("utf-16-le", "replace"), np.uint16) == 32)[at]
    new = np.ones(len(at) + 1, bool)
    new[1:-1] = w[1:] != w[:-1]
    return new[:-1], new[1:]


def _mark(f):
    return tuple((f.with_name(f.name + x).stat().st_mtime if f.with_name(f.name + x).exists() else 0) for x in ("", "-wal"))


def corpus():
    """All readings in memory; refreshed when they change, at most every two minutes."""
    with lock:
        m = _mark(READ)
        if "hay" in _c and (_c["mark"] == m or time.time() - _c["when"] < 120):
            return _c
        c = sqlite3.connect(READ, timeout=30)
        fix = corrections()
        pages, at, hay, own, lines, first, last_ = [], [0], [], [], [], [], []
        n, last = 0, None
        for p, ln, t, conf in c.execute("select page,n,text,conf from line order by page,n"):
            if p != last:
                if last is not None:
                    at.append(n)
                pages.append(p)
                last = p
            t = fix.get((p, ln)) or t
            k, i = codes(t)
            hay.append(k)
            a, b = _edges(t, i)
            first.append(a), last_.append(b)
            own.append(np.full(len(k), len(lines), np.int32))
            lines.append((p, ln, t, conf))
            n += len(k)
        if last is not None:
            at.append(n)
        c.close()
        _c.update(first=np.concatenate(first) if first else np.zeros(0, bool), last=np.concatenate(last_) if last_ else np.zeros(0, bool))
        _c.update(mark=m, when=time.time(), pages=pages, at=np.array(at, np.int64), lines=lines,
                  hay=np.concatenate(hay) if hay else np.zeros(0, np.uint8), own=np.concatenate(own) if own else np.zeros(0, np.int32))
        return _c


def find(q, limit=80):
    """-> [(page, line, text, errors, letters)] closest first, and how many pages match in all"""
    k, C = codes(q)[0], corpus()
    n = len(k)
    if n < 3 or not C["pages"]:
        return [], 0
    allow = n * FAR if n > 4 else .01
    P = len(C["pages"])
    out = np.zeros((P, 2))
    cuts = np.linspace(0, P, 7).astype(int)
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda i: _near(k, C["hay"], C["at"][cuts[i]:cuts[i + 1] + 1], *slips(), C["first"], C["last"], INSIDE, out[cuts[i]:cuts[i + 1]]), range(6)))
    ok = np.flatnonzero(out[:, 0] <= allow)
    res = []
    for p in ok:
        end = int(out[p, 1])
        a, b = C["own"][max(C["at"][p], end - n + 1)], C["own"][end]
        text = " ".join(C["lines"][i][2] for i in range(a, b + 1))
        res.append((round(float(out[p, 0]), 3), -C["lines"][a][3], C["pages"][p], C["lines"][a][1], text, end))
    res.sort()
    o, L = np.zeros((1, 2), np.int64), []
    for _, _, p, ln, t, end in res[:limit]:                          # shown to people: how many letters differ
        _best(k, C["hay"], np.array([max(0, end - n - n // 3), end + 1]), o)
        L.append((p, ln, t, int(o[0, 0]), n))
    return L, len(res)


# ---------------------------------------------------------------- corrections
CJ, CB, SKIP = PACK / "corrections.jsonl", PACK / "corrections.bin", ROOT / "data/skipped.json"


def corrections(key=None, whole=False):
    """whole: only lines confirmed from end to end. The others had a word or two put right and teach nothing yet."""
    out = {}
    if CJ.exists():
        for l in open(CJ, encoding="utf-8"):
            r = json.loads(l)
            if key is None or r["page"] == key:
                out[(r["page"], r["line"])] = "" if whole and r.get("part") else r["t"]
    return {k: t for k, t in out.items() if t}


def backup():
    """One copy a day, taken before the day's first change. The last 30 are kept."""
    if not CJ.exists():
        return
    d = ROOT / "backups"
    d.mkdir(exist_ok=True)
    f = d / f"corrections-{time.strftime('%Y%m%d')}.zip"
    if not f.exists():
        with zipfile.ZipFile(f.with_suffix(".part"), "w") as z:
            z.write(CJ, CJ.name), z.write(CB, CB.name)
            for x in ("edits.jsonl", "suggestions_no.jsonl", "letters_said.jsonl"):
                if (ROOT / "data" / x).exists():
                    z.write(ROOT / "data" / x, x)
        f.with_suffix(".part").replace(f)
        for old in sorted(d.glob("corrections-*.zip"))[:-30]:
            old.unlink()


def correct(key, n, text, split, raw, width, part=False):
    """Empty text takes a correction back."""
    with lock:
        PACK.mkdir(parents=True, exist_ok=True)
        backup()
        with open(CB, "ab") as b, open(CJ, "a", encoding="utf-8") as j:
            o = b.seek(0, 2)
            b.write(raw)
            j.write(json.dumps(dict(o=o, s=len(raw), w=width, t=clean(text), split=split, page=key, line=n, when=int(time.time()), **({"part": True} if part else {})),
                               ensure_ascii=False) + "\n")
        _c.pop("hay", None)                                          # search must see the new words


def recent(limit=30, lines=False):
    out = {}
    if CJ.exists():
        for l in open(CJ, encoding="utf-8"):
            r = json.loads(l)
            out.pop((r["page"], r["line"]), None)
            out[(r["page"], r["line"])] = r
    if lines:
        return [dict(page=r["page"], line=r["line"], text=r["t"], part=bool(r.get("part"))) for r in out.values() if r["t"]]
    return [dict(key=r["page"], n=r["line"], text=r["t"], when=r.get("when")) for r in list(out.values())[::-1] if r["t"]][:limit]


def skip(key, n):
    with lock:
        s = json.loads(SKIP.read_text()) if SKIP.exists() else []
        s.append([key, n])
        SKIP.write_text(json.dumps(s))


def worth_checking(cat, limit=20):
    """Lines that teach most: full lines the reader half understands, one per manuscript, from teachable pages."""
    C = corpus()
    seen = set(corrections()) | {tuple(x) for x in (json.loads(SKIP.read_text()) if SKIP.exists() else [])}
    used = {p for p, _ in seen}
    printed = {}
    if BOOKDB.exists():
        for p, L in sqlite3.connect(BOOKDB).execute("select page,lines from match where rank=0 and share>=.3"):
            printed[p] = {l[0] for l in json.loads(L)}
    from .shelf import WORDS, _vocab, quality
    V, best = _vocab() if WORDS.exists() else None, {}
    size = np.bincount(C["own"], minlength=len(C["lines"]))          # letters in each line
    for i in np.flatnonzero((size >= 18) & (size <= 80)):
        p, ln, t, conf = C["lines"][i]
        if p not in cat or cat[p]["split"] != "train" or (p, ln) in seen:
            continue
        s = 1 - abs(conf - .72) * 2.5 - (.35 if p in used else 0) - (.15 if ln in printed.get(p, ()) else 0)
        s += (hash((p, ln)) % 1000) / 4000                               # variety between equally good lines
        s += .08 if cat[p]["script"] in ("nastaliq", "ruqah") else 0      # the harder scripts have fewer examples
        if s > best.get(p, (0,))[0]:
            best[p] = (s, ln, t, conf)
    if V:                                                                # half the words are real: a person can finish it quickly
        near = lambda q: -.6 if q is None else -1.5 * abs(q - .6)
        best = {p: (s + near(quality(t, V)), ln, t, c) for p, (s, ln, t, c) in best.items()}
    top = sorted(((s, p, ln, t, c) for p, (s, ln, t, c) in best.items()), reverse=True)[:limit]
    return [dict(key=p, n=ln, text=t, conf=round(c, 2)) for _, p, ln, t, c in top]


# ---------------------------------------------------------------- books on the page, and links between manuscripts
_books = {}
_texts = threading.Lock()


def book_info():
    f = BOOKDIR / "books.json"
    if f.exists() and not _books:
        _books.update({b["uri"]: b for b in json.loads(f.read_text(encoding="utf-8"))})
    return _books


def books_on(key):
    """The typed books this page matches, best first, with the printed words of each matched line."""
    if not BOOKDB.exists():
        return []
    info, out = book_info(), []
    rows = sqlite3.connect(BOOKDB).execute("select uri,share,err,n,lines from match where page=? order by rank", (key,)).fetchall()
    with _texts:
        if rows and "T" not in _c:
            from .books import Texts
            _c["T"] = Texts()
        for u, share, err, n, lines in rows:
            b = info.get(u)
            if b:
                L = json.loads(lines)
                out.append(dict(uri=u, title=b["title"], author=b["author"], died=b["died"], share=share, err=err,
                                lines={l[0]: _c["T"].words(u, l[2], l[3]) for l in L} if len(out) < 3 else {}))
    return out


def same_text(key, limit=12):
    """Other manuscripts that show the same passage of the same book."""
    if not BOOKDB.exists():
        return []
    c = sqlite3.connect(BOOKDB)
    c.execute("create index if not exists by_uri on match(uri)")
    span = lambda L: (min(l[2] for l in L), max(l[3] for l in L))
    out = {}
    for u, lines in c.execute("select uri,lines from match where page=? and share>=.2", (key,)).fetchall():
        a, b = span(json.loads(lines))
        for p, s, L in c.execute("select page,share,lines from match where uri=? and page<>? and share>=.2", (u, key)):
            x, y = span(json.loads(L))
            o = min(b, y) - max(a, x)
            if o > 80 and o > out.get(p, 0):
                out[p] = o
    return sorted(out.items(), key=lambda v: -v[1])[:limit]


def matched():
    """Pages whose text is known: a printed book covers at least a third of it."""
    if not BOOKDB.exists():
        return set()
    return {p for p, in sqlite3.connect(BOOKDB).execute("select page from match where rank=0 and share>=.33")}


def same_work(key, cat, limit=24):
    """Other manuscripts of the same work: the same typed book covers them, or the catalogue gives the same title."""
    head = lambda k: skeleton(re.split(r"[/=:]", cat[k]["title"])[0])
    if _c.get("titles_of") != len(cat):
        by = {}
        for k in cat:
            if len(h := head(k)) >= 7:
                by.setdefault(h, []).append(k)
        _c.update(titles_of=len(cat), by_title=by)
    out = {k: "title" for k in _c["by_title"].get(head(key), ()) if cat[k]["id"] != cat[key]["id"]}
    if BOOKDB.exists():
        c = sqlite3.connect(BOOKDB)
        for u, in c.execute("select uri from match where page=? and rank=0 and share>=.4", (key,)).fetchall():
            for k, in c.execute("select page from match where uri=? and rank=0 and share>=.4", (u,)):
                if k in cat and cat[k]["id"] != cat[key]["id"]:
                    out[k] = "text"
    one = {}
    for k, why in out.items():                                           # one picture of each manuscript is enough
        one.setdefault(cat[k]["id"], (k, why))
    return sorted(one.values(), key=lambda x: x[1])[:limit]


def same_copyist(rid):
    """Manuscripts whose catalogue record names the same copyist. -> (name, ids)"""
    if "scribes" not in _c:
        from .kin import copyists, same_name
        n = copyists()
        by = {}
        for i, s in n.items():
            if same_name(s):
                by.setdefault(same_name(s), []).append(i)
        _c["scribes"] = (n, {i: v for v in by.values() for i in v})
    n, by = _c["scribes"]
    return n.get(rid, ""), [i for i in by.get(rid, []) if i != rid]


def same_hand(key, limit=8):
    """Pages written most alike. A hint only: see runs/kin.json for how often it is right."""
    f = ROOT / "data/kin.npz"
    if not f.exists():
        return []
    v = f.stat().st_mtime
    with lock:
        if _c.get("kv") != v:
            d = np.load(f, allow_pickle=False)
            _c.update(kv=v, kin=d["X"], kid={k: i for i, k in enumerate(d["keys"].tolist())}, kkeys=d["keys"].tolist())
    i = _c["kid"].get(key)
    if i is None:
        return []
    s = _c["kin"] @ _c["kin"][i]
    return [(_c["kkeys"][j], round(float(s[j]), 3)) for j in np.argsort(-s)[1:limit + 1]]


# ---------------------------------------------------------------- stamps
def stamps(cat, limit=4000):
    """Every stamp, look-alikes together. -> groups, largest first"""
    from .objects import DB as ODB, connect
    m = _mark(ODB)
    with lock:
        if _c.get("smark") == m:
            return _c["stamps"]
        c = connect()
        say = {(p, b): k for p, b, k in c.execute("select page,box,kind from verdict")}
        items = []
        for p, f in c.execute("select page,found from page"):
            for o in json.loads(f):
                b = json.dumps(o["box"])
                if say.get((p, b), o["kind"]) == "stamp" and p in cat:
                    items.append(dict(key=p, box=o["box"], sure=o.get("sure", 1)))
        c.close()
        f = ROOT / "data/stamp_groups.json"
        g = json.loads(f.read_text()) if f.exists() else {}
        for i in items:
            i["group"] = g.get(i["key"] + json.dumps(i["box"]))
        _c.update(smark=m, stamps=items[:limit])
        return _c["stamps"]


def verdict(key, box, kind):
    from .objects import connect
    if kind not in ("stamp", "decoration", "none"):
        raise ValueError("Unknown answer")
    c = connect()
    c.execute("insert or replace into verdict values(?,?,?)", (key, json.dumps([int(v) for v in box]), kind))
    c.commit()
    c.close()


# ---------------------------------------------------------------- catalogue details
FIELDS = [("245", "ac", "Title"), ("246", "a", "Other title"), ("100", "acd", "Author"), ("264", "c", "Date"), ("300", "ac", "Size"),
          ("340", "acdg", "Paper, ink and script"), ("500", "a", "Notes"), ("546", "a", "Language"), ("561", "a", "Owners"),
          ("562", "abc", "Stamps and decoration"), ("563", "a", "Binding"), ("583", "ahik", "Conservation"), ("700", "adt", "People and works"),
          ("600", "at", "About"), ("650", "ax", "Subject"), ("510", "ac", "References"), ("535", "ac", "Copies elsewhere"),
          ("050", "ab", "Shelf class"), ("949", "a", "Held by")]


def details(rid):
    if "marc" not in _c:
        from .catalog import PICS
        _c["marc"] = {}
        with open(PICS / "all_manuscripts.jsonl", encoding="utf-8-sig") as f:
            for l in f:
                r = json.loads(l)
                _c["marc"][r["folder_name"]] = r["fields"]
    out = []
    for tag, subs, name in FIELDS:
        v = []
        for fl in _c["marc"].get(rid, []):
            if fl["tag"] == tag:
                s = clean(" ".join(x for k, x in fl.get("subfields") or [] if k in subs))
                if s and s not in v:
                    v.append(s)
        if v:
            out.append([name, v])
    return out


# ---------------------------------------------------------------- export
def as_text(p):
    return "\r\n".join([p["title"] or p["call"], p["author"], p["call"], ""] + [l["fixed"] or l["text"] for l in p["lines"]]) + "\r\n"


def as_word(p):
    """A small right-to-left Word file, written by hand."""
    def par(t, size=32, bold=False):
        b = "<w:b/><w:bCs/>" if bold else ""
        return (f'<w:p><w:pPr><w:bidi/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Traditional Arabic" w:hAnsi="Traditional Arabic" w:cs="Traditional Arabic"/>'
                f'{b}<w:sz w:val="{size}"/><w:szCs w:val="{size}"/><w:rtl/></w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>')
    body = par(p["title"] or p["call"], 40, True) + (par(p["author"], 28) if p["author"] else "") + par(p["call"], 24)
    body += "".join(par(l["fixed"] or l["text"]) for l in p["lines"])
    f = io.BytesIO()
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="0" w:footer="0" w:gutter="0"/><w:bidi/></w:sectPr></w:body></w:document>')
    return f.getvalue()


def as_page_xml(p, image):
    """PAGE XML 2019, for Transkribus and eScriptorium."""
    pts = lambda q: " ".join(f"{max(0, int(x))},{max(0, int(y))}" for x, y in q)
    now, (w, h) = time.strftime("%Y-%m-%dT%H:%M:%S"), p["size"]
    L = "".join(f'<TextLine id="l{l["n"]}"><Coords points="{pts(l["poly"])}"/><Baseline points="{pts(l["base"])}"/>'
                f'<TextEquiv conf="{1 if l["fixed"] else l["conf"]:.3f}"><Unicode>{escape(l["fixed"] or l["text"])}</Unicode></TextEquiv></TextLine>'
                for l in p["lines"])
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15">'
            f'<Metadata><Creator>Manuscript reader</Creator><Created>{now}</Created><LastChange>{now}</LastChange></Metadata>'
            f'<Page imageFilename="{escape(image, {chr(34): "&quot;"})}" imageWidth="{w}" imageHeight="{h}" readingDirection="right-to-left">'
            f'<TextRegion id="r0"><Coords points="0,0 {w},0 {w},{h} 0,{h}"/>{L}</TextRegion></Page></PcGts>\n')


def as_table(cat):
    """The whole collection as a spreadsheet file Excel opens directly."""
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["Number", "Title", "Author", "Date", "Script in catalogue", "Lines found", "Average certainty", "Lines corrected",
                "Book found on the page", "Book author", "Share of page matched", "Stamps", "Decoration", "Lines with red ink"])
    C, fix = corpus(), corrections()
    n, s, k = {}, {}, {}
    for p, _, _, c in C["lines"]:
        n[p], s[p] = n.get(p, 0) + 1, s.get(p, 0) + c
    for p, _ in fix:
        k[p] = k.get(p, 0) + 1
    b, info = {}, book_info()
    if BOOKDB.exists():
        b = {p: (info.get(u, {}), h) for p, u, h in sqlite3.connect(BOOKDB).execute("select page,uri,share from match where rank=0")}
    o = facts()
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v      # never let a cell run as a formula
    for p, r in cat.items():
        bk, h = b.get(p, ({}, ""))
        x = o.get(p, {})
        w.writerow([safe(v) for v in (r["call"], r["title"], r["author"], r["date"], r["script"] or "", n.get(p, 0),
                                      round(s[p] / n[p], 3) if p in n else "", k.get(p, 0), bk.get("title", ""), bk.get("author", ""), h,
                                      x.get("stamp", 0), x.get("decoration", 0), x.get("red", 0))])
    return ("\ufeff" + f.getvalue()).encode("utf-8")


def facts():
    """page -> numbers of stamps, decorations and red lines"""
    from .objects import DB as ODB, connect
    if not ODB.exists():
        return {}
    m = _mark(ODB)
    with lock:
        if _c.get("fmark") != m:
            c, out = connect(), {}
            say = {(p, b): k for p, b, k in c.execute("select page,box,kind from verdict")}
            for p, f in c.execute("select page,found from page"):
                d = dict(stamp=0, decoration=0, red=0)
                red = set()
                for x in json.loads(f):
                    kind = say.get((p, json.dumps(x["box"])), x["kind"])
                    if kind == "red ink":
                        red.add(x["line"])
                    elif kind in d:
                        d[kind] += 1
                d["red"] = len(red)
                out[p] = d
            c.close()
            _c.update(fmark=m, facts=out)
        return _c["facts"]

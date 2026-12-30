"""The collection seen as a whole, from its own catalogue: when it was copied, who made it, and which work comments on which.

python -m reader.discover      print the numbers
"""
import json
import re
from collections import defaultdict

from .catalog import PICS
from .finds import western
from .text import clean, skeleton

_c = {}
ONLY = None                                                         # the manuscripts whose pictures are here; None counts the whole catalogue
SRC = PICS / "all_manuscripts.jsonl"
KINDS = [("شرح", "commentary"), ("حاشي", "gloss"), ("مختصر", "abridgement"), ("منتخب", "abridgement"), ("نظم", "verse"), ("رد", "reply"), ("شبهات", "reply"),
         ("تكمل", "sequel"), ("ترجم", "translation")]
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def hijri(s):
    """'[بين 1100-1199 هـ. = 1688-1785]' -> (1100, 1199); None when the catalogue does not know"""
    s = (s or "").translate(DIGITS).split("=")[0]
    y = [int(v) for v in re.findall(r"(?<!\d)\d{3,4}(?!\d)", s)]
    if not y or not all(150 <= v <= 1447 for v in y):
        return None
    a, b = min(y), max(y)
    return (a, b) if b - a <= 110 else None


def year(c, h=True):
    """Hijri to CE and back, by the mean lunar year; can be one off, so both ends are given"""
    if h:
        a = 1948439.5 + (c - 1) * 354.36667
        f = lambda jd: int((jd - 1721425.5) // 365.2425 + 1)
        return f(a), f(a + 354)
    a = 1721425.5 + (c - 1) * 365.2425
    f = lambda jd: int((jd - 1948439.5) // 354.36667 + 1)
    return f(a), f(a + 365)


def _name(s):
    return clean(re.sub(r"[،,.\s]+$", "", s or ""))


def _key(s):
    return skeleton(s)


def load():
    v = (SRC.stat().st_mtime, ONLY and len(ONLY))
    if _c.get("v") == v:
        return _c
    P, M, F = {}, {}, {}

    def person(name, dates, role, rid):
        k = _key(name)
        if len(k) < 4:
            return None
        p = P.setdefault(k, dict(name=name, dates="", roles=defaultdict(list)))
        if dates and not p["dates"]:
            p["dates"] = _name(dates)
        if rid not in p["roles"][role]:
            p["roles"][role].append(rid)
        return k

    with open(SRC, encoding="utf-8-sig") as f:
        for l in f:
            r = json.loads(l)
            rid, s = r["folder_name"], r["summary"]
            if ONLY is not None and rid not in ONLY:
                continue
            title = _name(re.split(r"\s*[/=]", s.get("title_245") or "")[0])
            M[rid] = dict(when=hijri(s.get("date_264")), title=title)
            linked = set()
            for tag in ("100", "700", "600"):
                for fl in r["fields"]:
                    if fl["tag"] != tag:
                        continue
                    d = dict(reversed(fl.get("subfields") or []))
                    name, t, role = _name(d.get("a")), _name(d.get("t")), d.get("e") or ""
                    if t and tag != "100":
                        w = _key(t)
                        if len(w) < 5 or w in linked or w == _key(title):
                            continue
                        linked.add(w)
                        kind = next((e for a, e in KINDS if a in (d.get("i") or "")), "about")
                        x = F.setdefault(w, dict(title=t, author=name, who=_key(name), links={}))
                        x["links"][rid] = kind
                        if name:
                            person(name, d.get("d"), "source", rid)
                    elif name:
                        what = "copyist" if "ناسخ" in role else "author" if tag == "100" else "about" if tag == "600" else "other"
                        person(name, d.get("d"), what, rid)
    head = defaultdict(list)
    for rid, m in M.items():
        head[_key(m["title"])].append(rid)
    for w, x in F.items():
        x["copies"] = head.get(w, [])
    _c.clear()
    _c.update(v=v, P=P, M=M, F=F)
    return _c


def overview(cat):
    d = load()
    T, wide = defaultdict(int), 0
    for rid, m in d["M"].items():
        if m["when"] and rid in cat:
            a, b = m["when"]
            if b - a > 30:                                          # only the century is known: no single bar can hold it
                wide += 1
            else:
                T[(a + b) // 2 // 25 * 25] += 1
    return dict(time=[[y, T.get(y, 0), western(y)] for y in range(min(T), max(T) + 1, 25)], dated=sum(T.values()) + wide, wide=wide, all=sum(r in cat for r in d["M"]),
                people=len(d["P"]), works=len(d["F"]), links=sum(len(x["links"]) for x in d["F"].values()))


def between(a, b, cat):
    L = [(sum(m["when"]) // 2, r) for r, m in load()["M"].items() if m["when"] and m["when"][1] - m["when"][0] <= 30 and a <= sum(m["when"]) // 2 <= b and r in cat]
    return [r for _, r in sorted(L)]


def people(q="", role="", limit=60):
    K, out = _key(q), []
    for k, p in load()["P"].items():
        n = {r: len(v) for r, v in p["roles"].items()}
        if K and K not in k and not all(_key(w) in k for w in q.split()) or role and not n.get(role):
            continue
        out.append(dict(id=k, name=p["name"], dates=p["dates"], n=n))
    out.sort(key=lambda p: -(p["n"].get(role, 0) if role else sum(p["n"].values())))
    return dict(all=len(out), people=out[:limit])


def person(k, cat):
    d = load()
    p = d["P"].get(k)
    if not p:
        raise ValueError("That person is not in the catalogue.")
    works = sorted((dict(id=w, title=x["title"], n=len(x["links"])) for w, x in d["F"].items() if x["who"] == k), key=lambda w: -w["n"])
    return dict(id=k, name=p["name"], dates=p["dates"], roles={r: [i for i in v if i in cat] for r, v in p["roles"].items() if r != "source"}, works=works)


def works(q="", limit=60):
    K = _key(q)
    L = [dict(id=w, title=x["title"], author=x["author"], n=len(x["links"]), copies=len(x["copies"])) for w, x in load()["F"].items() if not K or K in w or K in x["who"]]
    L.sort(key=lambda x: -x["n"])
    return dict(all=len(L), works=L[:limit])


def work(w, cat):
    d = load()
    x = d["F"].get(w)
    if not x:
        raise ValueError("That work is not in the catalogue.")
    by = defaultdict(dict)                                          # copies of one commentary stand together
    for rid, kind in x["links"].items():
        if rid in cat:
            t = d["M"][rid]["title"]
            g = by[kind].setdefault(_key(t) + "|" + _key(cat[rid]["author"] or "")[:14], dict(title=t, author=re.sub(r"[،,]\s*مؤلف.*$", "", cat[rid]["author"] or ""), ids=[]))
            g["ids"].append(rid)
            u = _key(t)
            if u in d["F"] and u != w:                              # a commentary that has commentaries of its own
                g["next"], g["more"] = u, len(d["F"][u]["links"])
    return dict(id=w, title=x["title"], author=x["author"], who=x["who"] if x["who"] in d["P"] else "", copies=[i for i in x["copies"] if i in cat],
                links={k: sorted(v.values(), key=lambda g: (-g.get("more", 0), -len(g["ids"]))) for k, v in by.items()})


ABJAD = dict(zip("ابجدهوزحطيكلمنسعفصقرشتثخذضظغ", [*range(1, 10), *range(10, 100, 10), *range(100, 1001, 100)]))


def abjad(s):
    """The sum of the letters' values, as writers of chronograms counted them: ة as ه, every alif and its hamza as 1"""
    s = s.translate(str.maketrans("أإآٱءىئؤةیکگپچژ", "اااا" + "ايي" + "وهيككبجز"))
    W = [(w, sum(ABJAD.get(c, 0) for c in w)) for w in re.findall(r"[^\W\d_]+", re.sub(r"[\u0610-\u061a\u064b-\u065f\u0670\u0640]", "", s))]
    return dict(words=W, total=sum(n for _, n in W))


if __name__ == "__main__":
    d = load()
    cat = {r: dict(author="") for r in d["M"]}
    o = overview(cat)
    print({k: v for k, v in o.items() if k != "time"}, "\n", o["time"])
    print([(p["name"], p["n"]) for p in people(role="copyist", limit=8)["people"]])
    W = works(limit=12)["works"]
    print([(w["title"], w["n"], w["copies"]) for w in W])
    x = work(W[0]["id"], cat)
    print(x["title"], {k: [(g["title"], len(g["ids"]), g.get("more")) for g in v[:4]] for k, v in x["links"].items()})
    print(year(1169), year(1755, False), year(1448), abjad("بسم الله الرحمن الرحيم")["total"], abjad("خراب")["total"])

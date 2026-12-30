"""What al-Mizan and Majma al-bayan say of a verse, in their own words.   python -m reader.tafsir build   -> data/tafsir.db

The typed books (OpenITI) are marked verse by verse. Al-Mizan explains several verses together and quotes each piece
before it speaks of it; so the pieces quoting the words of this verse are the ones shown, and only their beginning.
"""
import re
import sqlite3
import sys
import zipfile
from functools import lru_cache

from . import ROOT
from .text import skeleton

DB, SRC = ROOT / "data/tafsir.db", ROOT / "data/public/openiti-texts/texts.zip"
BOOKS = [("TafsirMizan.Tafsir04056", "الميزان في تفسير القرآن، الطباطبائي", "al-Mizan, al-Tabataba'i", 70),
         ("TafsirMajmacBayan.Tafsir04003", "مجمع البيان، الطبرسي", "Majma al-bayan, al-Tabarsi", 90)]
AR = re.compile(r"[\u0621-\u0652\u0670-\u06d3]+")


def tidy(s):
    s = re.sub(r"~~|ms\d+|Page\w+|^#+ ?|%~%", " ", s, flags=re.M)
    s = re.sub(r"\{\s*", "﴿", re.sub(r"\s*\}", "﴾", s))
    return re.sub(r"\s+", " ", re.sub(r"\s+([،.؛:])", r"\1", s)).strip()


def build():
    c = sqlite3.connect(DB.with_suffix(".part"))
    c.executescript("drop table if exists part; create table part(id integer primary key, src int, sura int, a int, b int, said text, text text)")
    with zipfile.ZipFile(SRC) as z:
        for src, (want, *_ ) in enumerate(BOOKS):
            f = next(x for x in z.namelist() if want in x and not x.endswith((".yml", "/", ".md")))
            s = z.read(f).decode("utf-8", "replace")
            n = 0
            for m in re.finditer(r"^### \|\| \[(\d+)\.(\d+)(?:-(\d+))?\]\s*$(.*?)(?=^### \||\Z)", s, re.M | re.S):
                sura, a, b, t = int(m[1]), int(m[2]), int(m[3] or m[2]), tidy(m[4])
                if src == 0:
                    bits = re.split(r"(?=(?:و?قوله|و?قوله سبحانه)(?:\s+تعالى)?\s*:?\s*﴿)", t)
                else:                                                # al-Tabarsi speaks of the meaning after readings, grammar and words
                    k = re.search(r"المعنى\s*:", t)
                    bits = [t[k.end():].strip()] if k else [t]
                for x in bits:
                    if len(x) < 60:
                        continue
                    q = " ".join(re.findall(r"﴿([^﴾]*)﴾", x[:400])[:1])
                    c.execute("insert into part(src,sura,a,b,said,text) values(?,?,?,?,?,?)", (src, sura, a, b, " ".join(skeleton(w) for w in AR.findall(q)), x[:1500]))
                    n += 1
            print(want, n, "pieces")
    c.execute("create index at on part(src,sura,a,b)")
    c.commit()
    c.close()
    DB.with_suffix(".part").replace(DB)
    print(f"{DB.stat().st_size / 1e6:.0f} MB")


def ready():
    return DB.exists()


def short(t, n):
    W = t.split()
    if len(W) <= n:
        return t
    cut = " ".join(W[:n])
    k = max(cut.rfind("."), cut.rfind("؛"))
    return (cut[:k + 1] if k > len(cut) * .55 else cut) + " …"


@lru_cache(500)
def look(sura, verse):
    """-> [dict(book, a, b, text)] at most one piece from each book"""
    if not ready():
        return []
    from .finds import _quran
    v = _quran()["verse"].get((sura, verse))
    if not v:
        return []
    own = [w[3] for w in _quran()["W"] if (w[0], w[1]) == (sura, verse)]
    have, pairs = set(own), set(zip(own, own[1:]))
    c, out = sqlite3.connect(DB), []
    for src, (_, ar, en, n) in enumerate(BOOKS):
        R = c.execute("select a,b,said,text from part where src=? and sura=? and a<=? and b>=? order by id", (src, sura, verse, verse)).fetchall()
        if not R:
            continue
        if src == 0:
            def fit(r):
                q = r[2].split()
                if not q:
                    return 0
                two = set(zip(q, q[1:]))
                return len(two & pairs) / max(1, len(two)) if two else (.5 if q[0] in have and len(q[0]) > 4 else 0)
            good = [r for r in R if fit(r) >= .8]
            if not good and R[0][0] == R[0][1]:
                good = R
            if not good:
                continue
            R = [max(good[:6], key=lambda r: (r[2].split()[:2] == own[:2], min(len(r[2].split()), 6), min(len(r[3]), 400)))]
        a, b, _, t = R[0]
        out.append(dict(book=dict(ar=ar, en=en), a=a, b=b, text=short(t, n)))
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
    from .finds import _quran
    V = list(_quran()["verse"])
    L = [look(*v) for v in V[::7]]
    print("of", len(L), "verses: al-Mizan", sum(any("Mizan" in x["book"]["en"] for x in l) for l in L), "Majma", sum(any("Majma" in x["book"]["en"] for x in l) for l in L))
    for v in ((24, 35), (2, 255), (33, 33), (112, 1)):
        print(v, *[f"{x['book']['en']} {x['a']}-{x['b']}: {x['text'][:330]}" for x in look(*v)], sep="\n  ")

"""What an old word means: the classical dictionaries, opened at the right root.

python -m reader.lexicon build     from the typed books (OpenITI) into data/lexicon.db, once
python -m reader.lexicon test      common words of known root

A word is taken back to its root by the dictionaries themselves: every form they use inside an entry points to that entry.
"""
import re
import sqlite3
import sys
import time
import zipfile
from collections import Counter, defaultdict
from itertools import combinations

from . import ROOT
from .text import MARKS, skeleton

DB, SRC = ROOT / "data/lexicon.db", ROOT / "data/public/openiti-texts/texts.zip"
# (name in the archive, short name, Arabic, English, order shown)
BOOKS = [("0666IbnAbiBakrZaynDinRazi.MukhtarSihah.JK000107", "mukhtar", "مختار الصحاح، الرازي", "Mukhtar al-Sihah, al-Razi"),
         ("0770IbnMuhammadFayyumiHamawi.MisbahMunir.JK001451", "misbah", "المصباح المنير، الفيومي", "al-Misbah al-Munir, al-Fayyumi"),
         ("0502RaghibIsbahani.Mufradat.JK001150", "mufradat", "مفردات ألفاظ القرآن، الراغب", "Words of the Quran, al-Raghib"),
         ("0393IbnHammadJawhari.SihahTajLugha.Masaha000955", "sihah", "الصحاح، الجوهري", "al-Sihah, al-Jawhari"),
         ("0816IbnMuhammadSharifJurjani.Tacrifat.JK000768", "terms", "التعريفات، الجرجاني", "Definitions of terms, al-Jurjani")]
A = "ء-غف-ي"
_c = {}


def _lines(z, want):
    n = next(n for n in z.namelist() if want in n and not n.endswith((".yml", "/")))
    s = z.read(n).decode("utf-8", "replace")
    s = s[s.find("#META#Header#End#") + 17:]
    s = re.sub(r"\n+~~", " ", s)
    s = re.sub(r"ms\d+|PageV\w+|@QB@|@QE@|@HAD\d*|%~%|\*!", " ", s)
    for l in s.split("\n"):
        if l.startswith("#"):
            yield " ".join(re.sub(r"[#|%]+|\(\s*\)", " ", l).split())


def entries(z, want, src):
    """-> (root as bare letters, head as printed, text)"""
    root, head, text = None, "", []
    done = lambda: [(root, head, " ".join(text).strip())] if root and len(" ".join(text)) > 12 else []
    for l in _lines(z, want):
        new = None
        if src == "mukhtar":
            m = re.match(rf"((?:[{A}] ){{2,4}}[{A}])(?= )", l)
            new = m and (m[1].replace(" ", ""), l[m.end():])
        elif src in ("misbah", "sihah"):
            new = (l, "") if re.fullmatch(rf"[{A}]{{3,5}}", MARKS.sub("", l)) else None
        elif src == "mufradat":
            m = re.match(rf"([{A}]{{2,5}}) ?:", l)
            new = m and (m[1], l[m.end():])
        else:
            m = re.match(rf"\d+ ((?:ال)?[{A}]{{2,}}(?: ال[{A}]+)?)", l)
            new = m and (m[1], re.sub(r"^\d+ ", "", l))
        if new:
            yield from done()
            head = MARKS.sub("", new[0])
            root, text = skeleton(head), [new[1]]
        elif root:
            text.append(l)
    yield from done()


WEAK = set("اوي")


def _holds(form, root):
    """Are the root's letters in the form, in order? Weak letters may change or drop."""
    i = 0
    for r in root:
        j = form.find(r, i)
        if j < 0:
            if r in WEAK:
                continue
            if len(root) == 3 and root[1] == root[2] and i and form[i - 1] == r:      # a doubled letter written once
                continue
            return False
        if r in WEAK and j - i > 1:
            continue
        i = j + 1
    return True


FRONT = ("وال", "فال", "بال", "كال", "ولل", "ال", "لل", "وب", "فب", "ول", "فل", "وس", "فس", "و", "ف", "ب", "ل", "ك", "س", "ا")
BACK = ("هما", "كما", "تما", "ها", "هم", "هن", "كم", "كن", "نا", "ته", "تها", "تهم", "وه", "وها", "وهم", "ات", "اته", "اتها", "ون", "ين", "ان", "وا", "تم", "ني", "يه", "ه", "ي", "ك", "ا", "ت", "ن")


def bare(w):
    """The word itself and what is left without the little words written onto it, the least cut first."""
    out = {w: 0}
    for f in ("",) + FRONT:
        if w.startswith(f):
            x = w[len(f):]
            for b in ("",) + BACK:
                y = x[:-len(b)] if b and x.endswith(b) else x if not b else None
                if y and len(y) >= 2:
                    c = (1 if f in ("ال", "وال", "بال", "و") else 2) * bool(f) + (1 + (len(b) == 1)) * bool(b)
                    out[y] = min(out.get(y, 99), c)
    return sorted(out.items(), key=lambda v: (v[1], -len(v[0])))


def build():
    t0 = time.time()
    tmp = DB.with_suffix(".part")
    tmp.unlink(missing_ok=True)
    c = sqlite3.connect(tmp)
    c.executescript("create table entry(id integer primary key, src text, root text, head text, text text); create table form(form text, root text, n int, primary key(form, root)) without rowid;")
    F, n = Counter(), Counter()
    with zipfile.ZipFile(SRC) as z:
        for want, src, *_ in BOOKS:
            for root, head, text in entries(z, want, src):
                c.execute("insert into entry(src,root,head,text) values(?,?,?,?)", (src, root, head, text[:12000]))
                n[src] += 1
                if src == "terms":
                    r = root[2:] if root.startswith("ال") and " " not in head else None
                    if r:
                        F[r, root] += 3
                    continue
                F[root, root] += 6
                for w in {skeleton(w) for w in re.findall(rf"[{A}\u064b-\u0652]+", text[:4000])}:
                    for y, cost in bare(w)[:12]:
                        if cost <= 2 and len(root) <= len(y) + 1 and len(y) <= len(root) + 4 and _holds(y, root):
                            F[y, root] += 2 if cost == 0 else 1
                            break
    c.executemany("insert into form values(?,?,?)", ((f, r, k) for (f, r), k in F.items()))
    c.execute("create index r on entry(root)")
    c.commit()
    c.close()
    tmp.replace(DB)
    print(dict(n), "forms", len(F), f"{DB.stat().st_size / 1e6:.0f} MB, {time.time() - t0:.0f}s")


def db():
    return sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=30)


def roots(word, c=None):
    """-> [(root, score)], the likeliest first"""
    c, w, S = c or db(), skeleton(word), defaultdict(float)
    for y, cost in bare(w):
        rows = c.execute("select root,n from form where form=?", (y,)).fetchall()
        for r, k in rows:
            if r.startswith("ال") and len(r) > 4:
                continue
            fit = sum(x not in WEAK for x in r)                         # firm letters the root explains
            left = len([x for x in y if x not in "اويتنمسه"]) - sum(x not in "اويتنمسه" for x in r)
            S[r] = max(S[r], k ** .5 / sum(x[1] for x in rows) ** .25 * .62 ** cost * (1 + .12 * fit) * .5 ** max(0, left))
    if not S or max(S.values()) < 1.3:                                  # not a form the dictionaries write out: by its pattern
        G = {}
        for y, cost in bare(w):
            for r, p in pattern(y):
                G[r] = max(G.get(r, 0), 1.25 * .62 ** cost * p)
        for r in list(G):
            if c.execute("select 1 from entry where root=? and src!='terms'", (r,)).fetchone():
                S[r] = max(S[r], G[r])
    return sorted(((r, s) for r, s in S.items() if s > 0), key=lambda v: -v[1])


def pattern(y):
    """Three or four letters of the word whose other letters only build its form (maf'ul, tafa'il, istif'al ...)"""
    out = {}
    for n in (3, 4):
        for I in combinations(range(len(y)), n):
            p, last = 1 if n == 3 else .8, I[-1]
            for i, x in enumerate(y):
                if i in I:
                    if x in WEAK:
                        p *= .55
                    continue
                if x in WEAK:
                    p *= .97 if i < last else .75
                elif x == "م" and i == 0:
                    p *= .97
                elif x == "ت" and (i == 0 or i == 1 and y[0] in "ام" or i == 2 and y[1] == "س" or i == 2 and y[0] in "ام"):
                    p *= .95
                elif x == "س" and i == 1 and y[0] in "اميت" and y[2:3] == "ت":
                    p *= .97
                elif x == "ن" and (i == 1 and y[0] in "ام"):
                    p *= .9
                else:
                    p = 0
                    break
            if p:
                r = "".join(y[i] for i in I)
                out[r] = max(out.get(r, 0), p)
    return out.items()


def look(word):
    if not DB.exists():
        raise ValueError("The dictionaries are not built yet.")
    c, w = db(), skeleton(word)
    top = roots(word, c)
    R = [r for r, s in top if s >= top[0][1] * .45][:4] if top else []
    names = {s: (a, e) for _, s, a, e in BOOKS}
    order = [b[1] for b in BOOKS]
    out = []
    for r in R:
        E = [dict(src=s, ar=names[s][0], en=names[s][1], text=t) for s, t in c.execute("select src,text from entry where root=? and src!='terms'", (r,))]
        E.sort(key=lambda e: order.index(e["src"]))
        if E:
            out.append(dict(root=r, entries=E))
    T, seen = [], set()
    for y, cost in bare(w):
        for h, t in c.execute("select head,text from entry where src='terms' and root in (?,?)", (y, "ال" + y)):
            if cost <= 2 and h not in seen:
                seen.add(h)
                T.append(dict(head=h, text=t))
    return dict(word=word, roots=out, terms=T[:3], terms_ar=names["terms"][0], terms_en=names["terms"][1])


KNOWN = """والكتاب كتب|المدرسة درس|استغفر غفر|مكتوب كتب|العلماء علم|فقال قول|يقولون قول|الصلاة صلو|طهارة طهر|المتعلمين علم|اجتهاد جهد|القضاة قضي|وسارعوا سرع|موازين وزن|الميزان وزن|يستحب حبب|المنطق نطق|البلاغة بلغ|والفصاحة فصح|اختلاف خلف|يجوز جوز|بيع بيع|نكاح نكح|الطلاق طلق|مسافر سفر|تصانيف صنف|رسالة رسل|الحكمة حكم|تحقيق حقق|الأصول اصل|والفروع فرع|استدلال دلل|القياس قيس|الناسخ نسخ|المنسوخ نسخ|عبادة عبد|معاملات عمل|شهادتهم شهد|الزكاة زكو|السموات سمو|الأنبياء نبا|فاعلم علم|حرارة حرر|برودة برد|الرطوبة رطب|يبوسة يبس|الأدوية دوي|النجوم نجم|والكواكب ككب|الحساب حسب|مقدار قدر|الدرهم درهم|فسبحان سبح|تعالى علو|الموجود وجد|ممكن مكن|واجب وجب|ممتنع منع|البصر بصر|وأبصارهم بصر"""


def test():
    c, ok, first, P = db(), 0, 0, [p.split() for p in KNOWN.split("|")]
    F = lambda r: r.replace("ي", "و").replace("ا", "و")
    for w, r in P:
        R = [F(x) for x, s in roots(w, c)[:4]]
        first += R[:1] == [F(r)]
        ok += F(r) in R
        if R[:1] != [F(r)]:
            print(w, r, "->", [(x, round(s, 2)) for x, s in roots(w, c)[:4]])
    print(f"root first: {first} of {len(P)}, among four: {ok}")


if __name__ == "__main__":
    {"build": build, "test": test}[(sys.argv + ["test"])[1]]()

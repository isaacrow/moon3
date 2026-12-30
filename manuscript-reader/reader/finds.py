"""What a page contains beyond its words: Quran verses, dates, and the formulas that name copyists, owners, endowments and titles.

python -m reader.finds           look through every page that was read, into data/finds.db
python -m reader.finds test      measure the verse finder on quotations marked in the typed books, letters spoiled as a reader spoils them

Quran text: Tanzil project (tanzil.net), CC BY 3.0, unchanged.
"""
import bisect
import json
import re
import sqlite3
import sys
import threading
import time
from collections import defaultdict

from . import ROOT
from .text import MARKS, distance, skeleton

QURAN, DB = ROOT / "data/quran", ROOT / "data/finds.db"
G = 6                                                               # letters per piece looked up
# letters that differ only by their dots count as one, and alif is left out: the Quran's own spelling drops it, and so do tired readers
SAME = str.maketrans({**dict.fromkeys("تثني", "ب"), **dict.fromkeys("جخ", "ح"), "ذ": "د", "ز": "ر", "ش": "س", "ض": "ص", "ظ": "ط", "غ": "ع", "ق": "ف", "ا": None})
_c, _lock = {}, threading.Lock()


def rasm(s):
    return skeleton(s).translate(SAME)


def _quran():
    with _lock:
        if not _c:
            d = [json.loads((QURAN / f"{f}.json").read_text(encoding="utf-8"))["data"]["surahs"] for f in ("clean", "uthmani")]
            W, fold, starts = [], [], []                            # words: (sura, verse, number in the verse, plain letters)
            at, verse, names, en = 0, {}, {}, {}
            for s, u in zip(*d):
                en[s["number"]] = s["englishName"]
                names[s["number"]] = MARKS.sub("", s["name"]).replace("ٱ", "ا").replace("سورة ", "").strip()
                for a, b in zip(s["ayahs"], u["ayahs"]):
                    n = (s["number"], a["numberInSurah"])
                    if n[1] == 1 and n[0] not in (1, 9):            # this source writes the opening formula in front of every sura
                        a, b = ({"text": " ".join(x["text"].replace("\ufeff", "").split()[4:])} for x in (a, b))
                    verse[n] = b["text"].strip()
                    for i, w in enumerate(w for w in a["text"].split() if skeleton(w)):
                        W.append((*n, i, skeleton(w)))
                        starts.append(at)
                        r = rasm(w)
                        fold.append(r)
                        at += len(r)
            f = "".join(fold)
            grams = defaultdict(list)
            for i in range(len(f) - G + 1):
                grams[f[i:i + G]].append(i)
            _c.update(W=W, f=f, starts=starts, grams=dict(grams), verse=verse, names=names, en=en, skip={i for i, w in enumerate(W) if (w[0], w[1]) in ((1, 1), (27, 30)) and w[2] >= (0 if w[0] == 1 else 4)})
    return _c


def verses(words, worst=.24):
    """words: the page's words in order -> [dict(a, b (last word), sura, verse, ...)] for each stretch that is Quran."""
    q = _quran()
    P, at, own = [], [], []
    n = 0
    for i, w in enumerate(words):
        r = rasm(w)
        P.append(r)
        at.append(n)
        own += [i] * len(r)
        n += len(r)
    p = "".join(P)
    hits = defaultdict(list)
    for i in range(len(p) - G + 1):
        g = q["grams"].get(p[i:i + G], ())
        if len(g) <= 150:
            for x in g:
                hits[(x - i) // 6].append((i, x))
    found = []
    for d in list(hits):
        H = sorted(hits[d] + hits.get(d + 1, []))                   # letters lost or added shift the rest a little
        run = [H[0]]
        for h in H[1:] + [(10 ** 9, 0)]:
            if h[0] - run[-1][0] <= 16:
                run.append(h)
                continue
            if len({x[0] for x in run}) >= 4:
                found.append((run[0][0], run[-1][0] + G, run[0][1], run[-1][1] + G))
            run = [h]
    out, W, S = [], q["W"], q["starts"]
    for a, b, x, y in sorted(set(found), key=lambda v: v[0] - v[1]):
        i, j = own[a], own[b - 1]
        k, l = bisect.bisect_right(S, x) - 1, bisect.bisect_right(S, y - 1) - 1
        have = [skeleton(w) for w in words]
        near = lambda s, t: distance(s, t) <= max(1, len(t) * .34)
        while i > 0 and k > 0 and W[k - 1][0] == W[k][0] and near(have[i - 1], W[k - 1][3]):
            i, k = i - 1, k - 1
        while j + 1 < len(words) and l + 1 < len(W) and W[l + 1][0] == W[l][0] and near(have[j + 1], W[l + 1][3]):
            j, l = j + 1, l + 1
        # the ends must be right by themselves: drop words that only came along
        while i < j and k < l and not near(have[i], W[k][3]):
            i, k = i + 1, k + 1
        while i < j and k < l and not near(have[j], W[l][3]):
            j, l = j - 1, l - 1
        s, t = "".join(have[i:j + 1]), "".join(w[3] for w in W[k:l + 1])
        if l - k + 1 < 4 or len(t) < 15 or W[k][0] != W[l][0] or sum(v not in q["skip"] for v in range(k, l + 1)) < 3:
            continue
        if len(re.sub("بسم الله الرحمن الرحيم|الحمد لله رب العالمين|الحمد لله الذي( خلق)?|رب العالمين", "", " ".join(w[3] for w in W[k:l + 1])).split()) < 3:
            continue                                                # words every author opens with, not a quotation
        e = distance(s, t) / len(t)
        if e > (worst if len(t) >= 24 else .14):                    # short stretches must fit better
            continue
        out.append(dict(a=i, b=j, k=k, l=l, err=round(e, 3), n=len(t), sura=W[k][0], name=q["names"][W[k][0]], en=q["en"][W[k][0]], verse=W[k][1], to=W[l][1], text=" ".join(w[3] for w in W[k:l + 1])))
    keep = []
    for v in sorted(out, key=lambda v: -(v["n"] * (1 - 2 * v["err"]))):
        twin = next((o for o in keep if min(o["b"], v["b"]) - max(o["a"], v["a"]) >= 0), None)
        if twin is None:
            keep.append(dict(v, also=0))
        elif twin["text"] == v["text"] and twin["k"] != v["k"]:
            twin["also"] += 1
    for v in keep:
        v["full"] = [[f"{x}", q["verse"][(v["sura"], x)]] for x in range(v["verse"], min(v["to"], v["verse"] + 3) + 1)]
    return sorted(keep, key=lambda v: v["a"])


ONES = dict(zip("واحد احدي احد اثنين اثنتين اثني اثنتي اثنان ثلاث ثلاثه اربع اربعه خمس خمسه ست سته سبع سبعه ثمان ثماني ثمانيه ثمن تسع تسعه".split(),
                (1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 8, 8, 9, 9)))
TENS = dict(zip("عشر عشره عشرين عشرون ثلاثين ثلاثون اربعين اربعون خمسين خمسون ستين ستون سبعين سبعون ثمانين ثمانون تسعين تسعون".split(),
                (10, 10, 20, 20, 30, 30, 40, 40, 50, 50, 60, 60, 70, 70, 80, 80, 90, 90)))
HUND = {**dict(مايه=100, ميه=100, مايتين=200, ميتين=200, مايتان=200, الف=1000), **{f"{h}{m}": 100 * v for h, v in dict(ثلاث=3, ثلث=3, اربع=4, خمس=5, ست=6, سبع=7, ثمان=8, ثماني=8, ثمن=8, تسع=9).items() for m in ("مايه", "ميه")}}
NUM = {**ONES, **TENS, **HUND}
MONTHS = {"المحرم": 1, "محرم": 1, "صفر": 2, "ربيع": 3, "جمادي": 5, "رجب": 7, "شعبان": 8, "رمضان": 9, "شوال": 10, "القعده": 11, "الحجه": 12}


def _number(w):
    """A number word, one wrong letter forgiven in the longer ones."""
    for x in (w, w[1:] if w.startswith("و") else w, w[2:] if w.startswith("ال") else w, w[3:] if w.startswith("وال") else w):
        if x in NUM:
            return NUM[x], 0
    x = w[1:] if w.startswith("و") else w
    if len(x) >= 5:
        c = {v for k, v in NUM.items() if len(k) >= 5 and abs(len(k) - len(x)) <= 1 and distance(k, x) == 1}
        if len(c) == 1:
            return c.pop(), 1
    return None


def western(h):
    """Hijri year -> the one or two years it touches."""
    a = 621.5774 + h * .970224
    x, y = int(a), int(a + .970224)
    return f"{x}" if x == y else f"{x}-{y}"


def dates(words):
    K, out, i = [skeleton(w) for w in words], [], 0
    while i < len(K):
        if K[i] not in ("سنه", "عام", "بسنه", "لسنه", "وسنه", "سال", "شهور"):
            i += 1
            continue
        j, total, bad, seen = i + 1, 0, 0, []
        m = re.fullmatch(r"[0-9]{3,4}", "".join(str(int(c)) if c.isdigit() else c for c in K[j])) if j < len(K) else None
        if m:
            total, seen, j = int(m[0]), [100], j + 1
        else:
            while j < len(K) and j - i < 9:
                if K[j] in ("و", "من", "") and seen:
                    j += 1
                    continue
                if K[j] in ("مايه", "ميه") and seen and 3 <= seen[-1] <= 9:       # "seven hundred" in two words
                    total += seen[-1] * 99
                    seen[-1] = 100
                    j += 1
                    continue
                r = _number(K[j])
                if not r:
                    break
                total, bad, j = total + r[0], bad + r[1], j + 1
                seen.append(r[0])
        while j - 1 > i and K[j - 1] in ("و", "من", ""):
            j -= 1
        if 100 <= total <= 1450 and any(v >= 100 for v in seen) and len(seen) == len({(v >= 1000) * 3 + (100 <= v < 1000) * 2 + (10 <= v < 100) for v in seen}):
            month = next((words[x] for x in range(max(0, i - 5), i) if K[x] in MONTHS), None)
            out.append(dict(a=i, b=j - 1, year=total, ce=western(total), month=month, sure=not bad))
        i = max(j, i + 1)
    return out


# (kind, words as they appear, how many of the following words to show)
SAY = [("copyist", ("علي يد", "كتبه", "وكتبه", "نسخه", "نسخه بيده", "كتبه بيده", "حرره", "نمقه", "علقه", "وعلقه", "علقه لنفسه", "بخط", "كاتبه", "بقلم"), 9),
       ("end", ("تم الكتاب", "تمت الرساله", "تمت بعون", "وقع الفراغ", "الفراغ من", "تم بحمد", "تم بعون", "نجز الكتاب", "كمل الكتاب", "تمت الكتاب", "اخر الكتاب"), 9),
       ("owner", ("ملكه", "تملكه", "في ملك", "الي ملك", "من كتب", "في نوبه", "دخل في", "استصحبه", "من ممتلكات", "صاحبه ومالكه"), 8),
       ("endowment", ("وقف هذا", "وقف لله", "هذا وقف", "اوقف هذا", "حبس لله", "وقفا صحيحا", "وقف وحبس", "لا يباع ولا"), 9),
       ("title", ("وسميته", "وسميتها", "سميته", "سميتها", "وسميناه", "ناميدم"), 7),
       ("book", ("المسمي", "المسماه", "الموسوم", "الموسومه"), 6),
       ("author", ("يقول العبد", "يقول الفقير", "فيقول العبد", "فيقول الفقير", "فيقول المفتقر", "يقول راجي", "اما بعد فيقول", "تاليف الشيخ", "تصنيف الشيخ"), 10),
       ("checked", ("بلغ مقابله", "بلغ مقابله", "قوبل", "بلغ قراءه", "بلغ قراه", "بلغ سماعا", "صح مقابله"), 7)]
SAY = [(k, sorted({tuple(p.split()) for p in ps}, key=lambda p: -len(p)), n) for k, ps, n in SAY]


# words people use for themselves in such notes. "His books" and "his property" stand in ordinary sentences too, so a name must follow
SELF = set("العبد عبد الفقير فقير الحقير حقير احقر افقر اقل اضعف الضعيف المذنب الراجي المحتاج الجاني العاصي الاقل بيده لنفسه مولانا السيد سيد الشيخ الحاج محمد احمد علي حسن حسين ابراهيم يوسف مصطفي عمر عثمان محمود اسماعيل".split())


def _names(K, i):
    return any(w in SELF or w.startswith("عبدال") for w in K[i:i + 2])


def formulas(words):
    K, out, end = [skeleton(w) for w in words], [], defaultdict(lambda: -1)
    for i in range(len(K)):
        for kind, ps, n in SAY:
            if i <= end[kind]:
                continue
            for p in ps:
                if len(K) - i > len(p) and all(K[i + x] == w for x, w in enumerate(p)):
                    if kind in ("copyist", "owner") and not _names(K, i + len(p)) or kind == "book" and not K[i + len(p)].startswith("ب"):
                        continue
                    b = min(len(K) - 1, i + len(p) + n - 1)
                    out.append(dict(kind=kind, a=i, b=b, cue=len(p)))
                    end[kind] = b
                    break
    return out


def look(lines):
    """lines: the page as read() gives it -> what was found, with the lines and the place of each word."""
    W = []
    for l in lines:
        t = (l.get("fixed") or l["text"] or "").split()
        W += [(w, l["n"]) for w in t if skeleton(w)]
    words = [w[0] for w in W]
    from . import hadith
    V, S = verses(words), []
    if hadith.ready():                                              # a verse stands in the hadith books too: the Quran comes first
        for x in hadith.look(words):
            inside = sum(max(0, min(x["b"], v["b"]) - max(x["a"], v["a"]) + 1) for v in V)
            size = x["b"] - x["a"] + 1
            if inside < .5 * size and (size > 60 or sum(v["b"] - v["a"] + 1 for v in verses(x["text"].split())) < .5 * len(x["text"].split())):
                S.append(x)
    spot = lambda x: dict(lines=sorted({w[1] for w in W[x["a"]:x["b"] + 1]}, key=[w[1] for w in W].index), said=" ".join(words[x["a"]:x["b"] + 1]))
    return dict(verses=[dict({k: v for k, v in x.items() if k not in "kl"}, **spot(x)) for x in V],
                sayings=[dict(x, **spot(x)) for x in S],
                dates=[dict(x, **spot(x)) for x in dates(words)],
                notes=[dict(x, **spot(x)) for x in formulas(words)])


def store():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("create table if not exists page(page text primary key, stamp text, verses int, dates int, notes int, found text) without rowid")
    if "sayings" not in [r[1] for r in c.execute("pragma table_info(page)")]:
        c.execute("alter table page add column sayings int default 0")
        c.commit()
    return c


LOOK = "2|"                                                         # raised when the finders learn something new, so every page is looked at again


def keep(page, model, f):
    return page, LOOK + model, len(f["verses"]), len(f["dates"]), len(f["notes"]), json.dumps(f, ensure_ascii=False), len(f["sayings"])


def main():
    """Every page read so far; pages whose reading did not change are passed over."""
    from . import index
    c, r, t0, n = store(), index.connect(), time.time(), 0
    have = dict(c.execute("select page,stamp from page"))
    todo, rows = [(p, m) for p, m in r.execute("select page,model from page").fetchall() if have.get(p) != LOOK + m], []

    def put():                                                      # all at once and quickly, so the app never waits for the file
        c.executemany("insert or replace into page(page,stamp,verses,dates,notes,found,sayings) values(?,?,?,?,?,?,?)", rows)
        c.commit()
        rows.clear()
    for p, m in todo:
        try:
            order = {n: i for i, n in enumerate(_order(p))}
            L = sorted((dict(n=n, text=x) for n, x in r.execute("select n,text from line where page=?", (p,)) if n in order), key=lambda l: order[l["n"]])
        except (OSError, ValueError):
            continue
        f = look(L)
        rows.append(keep(p, m, f))
        n += 1
        if n % 200 == 0:
            put()
            print(n, "of", len(todo), f"{time.time() - t0:.0f}s", flush=True)
    put()
    print("pages", n, "with verses", c.execute("select count(*) from page where verses>0").fetchone()[0], "with dates", c.execute("select count(*) from page where dates>0").fetchone()[0],
          "with hadith", c.execute("select count(*) from page where sayings>0").fetchone()[0], "with notes", c.execute("select count(*) from page where notes>0").fetchone()[0], f"{time.time() - t0:.0f}s")


def _order(p):
    from . import teach
    from .harvest import PAGES
    return teach.order(json.loads((PAGES / f"{p}.json").read_text(encoding="utf-8"))["lines"])


def spoil(s, rate, rng):
    """Mistakes like the reader's: mostly dots, then lost and added letters."""
    twins = ["بتثني", "جحخ", "دذ", "رز", "سش", "صض", "طظ", "عغ", "فق"]
    o = []
    for ch in s:
        if ch != " " and rng.random() < rate:
            x = rng.random()
            tw = next((t for t in twins if ch in t), None)
            if x < .55 and tw:
                o.append(rng.choice([z for z in tw if z != ch]))
            elif x < .8:
                pass
            else:
                o.append(rng.choice("ابتجدرسعفكلمنهوي"))
        else:
            o.append(ch)
    return "".join(o)


def test(seconds=50):
    import random
    import zipfile
    rng, t0 = random.Random(5), time.time()
    _quran()
    A = {r: defaultdict(lambda: [0, 0]) for r in (0, .1, .2)}
    false, clean, taken = 0, 0, 0
    whole = " " + " ".join(w[3] for w in _c["W"]) + " "
    with zipfile.ZipFile(ROOT / "data/public/openiti-texts/texts.zip") as z:
        names = [n for n in z.namelist() if not n.endswith("/") and z.getinfo(n).file_size < 3e6]
        rng.shuffle(names)
        for name in names:
            if time.time() - t0 > seconds:
                break
            s = re.sub(r"ms\d+|PageV\w+|[#~|%]", " ", z.read(name).decode("utf-8", "replace"))
            Q = [m for m in re.finditer(r"@QB@(.{12,300}?)@QE@", s, re.S)]
            for m in rng.sample(Q, min(4, len(Q))):
                true = [w for w in re.sub(r"[^\w\s]", " ", m[1]).split() if skeleton(w)]
                if len(true) < 4 or " " + " ".join(skeleton(w) for w in true) + " " not in whole:
                    continue                                        # the typist's mark is not a verse word for word
                L = re.sub(r"@Q\w@|[^\w\s]", " ", s[max(0, m.start() - 160):m.start()]).split()[1:]
                R = re.sub(r"@Q\w@|[^\w\s]", " ", s[m.end():m.end() + 160]).split()[:-1]
                taken += 1
                for rate in A:
                    w = spoil(" ".join(L + true + R), rate, rng).split()
                    V = verses(w)
                    ok = any(v["b"] >= len(L) and v["a"] < len(L) + len(true) and v["text"].split()[0] in {skeleton(x) for x in true + L + R} for v in V)
                    k = "4-6 words" if len(true) < 7 else "7 or more"
                    A[rate][k][0] += ok
                    A[rate][k][1] += 1
            if Q and not rng.random() < .3:
                continue
            w = [x for x in re.sub(r"[^\w\s]", " ", s[len(s) // 2:len(s) // 2 + 9000]).split() if skeleton(x)][:900]
            rng.shuffle(w)                                          # real words in no order: every verse found here is false
            clean += len(w)
            false += len(verses(w))
    print(taken, "marked quotations")
    for r, d in A.items():
        print(f"letters spoiled {r:.0%}:", {k: f"{a}/{b} = {a / max(1, b):.0%}" for k, (a, b) in d.items()})
    print(f"false finds: {false} in {clean} shuffled words")


if __name__ == "__main__":
    test() if sys.argv[1:] == ["test"] else main()

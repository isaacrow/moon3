"""Hadith quoted on a page, found in the main collections even where letters were misread.

python -m reader.hadith build     from the typed books (OpenITI) into data/hadith, once
python -m reader.hadith test      find passages again after spoiling their letters; and look for false ones in shuffled words

The same shapes-without-dots as reader/finds.py, 12 letters at a time, then word by word to the ends of the quotation.
"""
import json
import re
import sys
import time
import zipfile
from collections import Counter, defaultdict
from functools import lru_cache

import numpy as np

from . import ROOT
from .finds import SAME
from .text import distance, skeleton

DIR, SRC, K = ROOT / "data/hadith", ROOT / "data/public/openiti-texts/texts.zip", 12
BOOKS = [("0329IbnYacqubKulayni.Kafi.Shia001122", "الكافي، الكليني", "al-Kafi, al-Kulayni"),
         ("ManLaYahduruhuFaqih.Shia001149", "من لا يحضره الفقيه، الصدوق", "Man la yahduruhu al-faqih, al-Saduq"),
         ("ShaykhTusi.TahdhibAhkam.Zaydiyya0000302", "تهذيب الأحكام، الطوسي", "Tahdhib al-ahkam, al-Tusi"),
         ("ShaykhTusi.Istibsar.Shia001157", "الاستبصار، الطوسي", "al-Istibsar, al-Tusi"),
         ("SharifRadi.NahjBalagha.Shia20200618", "نهج البلاغة", "Nahj al-balagha"),
         ("Saduq.Khisal.Shia001137", "الخصال، الصدوق", "al-Khisal, al-Saduq"),
         ("Saduq.Amali.Shia001134", "الأمالي، الصدوق", "al-Amali, al-Saduq"),
         ("Saduq.CuyunAkhbarRida.Shia001142", "عيون أخبار الرضا، الصدوق", "Uyun akhbar al-Rida, al-Saduq"),
         ("TuhafCuqul.Shia001153", "تحف العقول، الحراني", "Tuhaf al-uqul, al-Harrani"),
         ("0256Bukhari.Sahih.JK000110", "صحيح البخاري", "Sahih al-Bukhari"),
         ("0261Muslim.Sahih.Shamela0001727", "صحيح مسلم", "Sahih Muslim"),
         ("AbuDawudSijistani.Sunan.JK000142", "سنن أبي داود", "Sunan Abi Dawud"),
         ("0279Tirmidhi.Sunan.JK000140", "سنن الترمذي", "Sunan al-Tirmidhi"),
         ("0303Nasai.SunanSughra.JK000130", "سنن النسائي", "Sunan al-Nasa'i"),
         ("0273IbnMaja.Sunan.JK000141", "سنن ابن ماجه", "Sunan Ibn Maja"),
         ("0179MalikIbnAnas.Muwatta.Shamela0028107", "الموطأ، مالك", "al-Muwatta, Malik")]
CODE = {c: i for i, c in enumerate("ابحدرسصطعفكلمنهوي", 1)}
_c = {}


# praise and blessing, numbers and dates: written everywhere, so they do not show that a saying is quoted
STOCK = {skeleton(w) for w in """الحمد لله رب العالمين والصلاة والسلام على خير خلقه محمد وآله الطاهرين الطيبين أجمعين وصحبه وسلم تسليما كثيرا سيدنا نبينا نبيه رسوله
خيرته وعترته عترته ولي ومستحقه الأكرمين المعصومين الأخيار الأطهار المرسلين النبيين وخاتم خاتم الأنبياء والمرسلين بسم الرحمن الرحيم وبه نستعين والعاقبة للمتقين أشهد وأشهد
أن لا إله إلا وحده شريك عبده ورسوله تعالى وتعالى تبارك سبحانه وجل عز
واحد واحدة وواحد اثنان اثنين اثنتين واثنين ثلاثة ثلاث وثلاث أربع أربعة وأربع خمس خمسة وخمس ست ستة وست سبع سبعة وسبع ثمان ثمانية وثمان تسع تسعة وتسع عشر عشرة عشرون عشرين وعشرين
ثلاثين وثلاثين أربعين وأربعين خمسين وخمسين ستين وستين سبعين وسبعين ثمانين وثمانين تسعين وتسعين مائة ومائة مائتين ومائتين ألف وإحدى إحدى
يوم الجمعة السبت الأحد الاثنين الثلاثاء الأربعاء الخميس شهر ربيع الأول الآخر الثاني جمادى رجب شعبان رمضان شوال القعدة الحجة محرم صفر سنة ليال ليلة خلون بقين مضين""".split()}


def fold(s):
    return [CODE.get(x, 20) for x in skeleton(s).translate(SAME)]


def grams(c):
    c, v = np.asarray(c, np.uint64), None
    if len(c) < K:
        return np.zeros(0, np.uint64)
    v = np.zeros(len(c) - K + 1, np.uint64)
    for i in range(K):
        v = (v << np.uint64(5)) | c[i:len(c) - K + 1 + i]
    return v


def build():
    t0 = time.time()
    DIR.mkdir(exist_ok=True)
    words, L, W, books, marks, memo, n = [], [], [], [], [], {}, 0
    with zipfile.ZipFile(SRC) as z:
        names = z.namelist()
        for want, ar, en in BOOKS:
            f = next(x for x in names if want in x and not x.endswith((".yml", "/")))
            s = z.read(f).decode("utf-8", "replace")
            s = s[s.find("#META#Header#End#") + 17:]
            s = re.sub(r"ms\d+|@\w+@|@HAD\d*|%~%", " ", s)
            first, last = len(words), 0
            for m in re.finditer(r"PageV(\d+)P(\d+)|[\u0621-\u0652\u0670-\u06d3]+", s):
                if m[1]:                                            # the mark stands at the foot of its page
                    if len(words) > last:
                        marks.append((len(words), int(m[1]), int(m[2])))
                        last = len(words)
                    continue
                w = m[0]
                if w not in memo:
                    memo[w] = fold(w)
                if memo[w]:
                    words.append(w)
                    W.append(n)
                    L += memo[w]
                    n += len(memo[w])
            books.append(dict(ar=ar, en=en, first=first, end=len(words)))
            print(en, len(words) - first, "words", flush=True)
    g = grams(L)
    o = np.argsort(g, kind="stable").astype(np.uint32)
    g = g[o]
    u, a, k = np.unique(g, return_index=True, return_counts=True)
    keep = np.repeat(k <= 120, k)                                   # openings of every chain say nothing
    np.save(DIR / "keys.npy", g[keep])
    np.save(DIR / "pos.npy", o[keep])
    np.save(DIR / "word.npy", np.array(W, np.uint32))
    np.save(DIR / "marks.npy", np.array(marks, np.uint32))
    V = {w: i for i, w in enumerate(dict.fromkeys(words))}
    np.save(DIR / "ids.npy", np.array([V[w] for w in words], np.uint32))
    common = [w for w, _ in Counter(skeleton(w) for w in words).most_common(170)]
    (DIR / "books.json").write_text(json.dumps(dict(books=books, vocabulary=list(V), common=common), ensure_ascii=False), encoding="utf-8")
    print(len(words), "words", n, "letters", f"{sum(f.stat().st_size for f in DIR.iterdir()) / 1e6:.0f} MB {time.time() - t0:.0f}s")


@lru_cache(200000)
def near(s, t):
    return s == t or abs(len(s) - len(t)) <= 3 and distance(s, t) <= max(1 if len(t) > 2 else 0, len(t) * .34)


def ready():
    return (DIR / "books.json").exists()


def _load():
    if not _c:
        d = json.loads((DIR / "books.json").read_text(encoding="utf-8"))
        _c.update({k: np.load(DIR / f"{k}.npy", mmap_mode="r") for k in ("keys", "pos", "word", "marks", "ids")},
                  books=d["books"], V=d["vocabulary"], S=[skeleton(w) for w in d["vocabulary"]], common=set(d["common"]), first=np.array([b["first"] for b in d["books"]]))
    return _c


def look(words, worst=.27):
    """words of the page in order -> [dict(a, b, book, volume, page, text, err, also)]"""
    q, P, own = _load(), [], []
    have = [skeleton(w) for w in words]
    for i, w in enumerate(words):
        f = fold(w)
        P += f
        own += [i] * len(f)
    g = grams(P)
    if not len(g):
        return []
    lo, hi = np.searchsorted(q["keys"], g, "left"), np.searchsorted(q["keys"], g, "right")
    H = defaultdict(list)
    for i in np.flatnonzero(hi > lo):
        for x in q["pos"][lo[i]:hi[i]]:
            H[(int(x) - int(i)) // 8].append((int(i), int(x)))
    seeds = set()
    for d in list(H):
        R = sorted(H[d] + H.get(d + 1, []))
        run = [R[0]]
        for h in R[1:] + [(10 ** 9, 0)]:
            if h[0] - run[-1][0] <= 40:
                run.append(h)
                continue
            if len({x[0] for x in run}) >= 3:
                seeds.add((run[0][0], run[-1][0] + K, run[0][1], run[-1][1] + K))
            run = [h]
    S, ids, wd, n = q["S"], q["ids"], q["word"], len(q["ids"])
    at = lambda k: S[ids[k]]
    out, taken, busy = [], [], Counter()
    for a, b, x, y in sorted(seeds, key=lambda v: v[0] - v[1])[:400]:
        i, j = own[a], own[b - 1]
        k, l = int(np.searchsorted(wd, np.uint32(x), "right")) - 1, int(np.searchsorted(wd, np.uint32(y - 1), "right")) - 1
        if any(t[0] <= i and j <= t[1] and t[2] <= k and l <= t[3] for t in taken):
            continue
        bk = int(np.searchsorted(q["first"], k, "right")) - 1
        spot = (i + j) // 2 // 6
        if busy[spot, bk] >= 2 or busy[spot] >= 16:                 # the same saying again and again: enough of it was looked at
            continue
        busy[spot, bk] += 1
        busy[spot] += 1
        A, Z = q["books"][bk]["first"], q["books"][bk]["end"]

        def step(i, k, d):
            """one word on, on both sides; a word split, joined, lost or added is stepped over"""
            for di, dk in ((1, 1), (2, 1), (1, 2), (2, 2)):
                pi, pk = i + d * di, k + d * dk
                if not (0 <= pi < len(have) and A <= pk < Z):
                    continue
                s = "".join(have[min(i + d, pi):max(i + d, pi) + 1])
                t = "".join(at(v) for v in range(min(k + d, pk), max(k + d, pk) + 1))
                if near(s, t) or di == dk == 2 and near(have[pi], at(pk)) and len(at(pk)) > 3:
                    return pi, pk
        while (s := step(i, k, -1)):
            i, k = s
        while (s := step(j, l, 1)):
            j, l = s
        while i < j and k < l and not near(have[i], at(k)):
            i, k = i + 1, k + 1
        while i < j and k < l and not near(have[j], at(l)):
            j, l = j - 1, l - 1
        taken.append((i, j, k, l))
        if l - k > 400:
            l = k + 400
        T = [at(v) for v in range(k, l + 1)]
        t, s = "".join(T), "".join(have[i:j + 1])
        firm = sum(w not in q["common"] and w not in STOCK and len(w) > 2 for w in T)
        if firm < 6 or len(t) < 28:
            continue
        e = distance(s, t) / len(t)
        if e > (worst if len(t) >= 60 else .2):
            continue
        m = int(np.searchsorted(q["marks"][:, 0], np.uint32(k), "right"))
        vp = q["marks"][m] if m < len(q["marks"]) and q["marks"][m][0] <= Z else (0, 0, 0)
        out.append(dict(a=i, b=j, n=firm, err=round(e, 3), end=int(l), book=bk, volume=int(vp[1]), page=int(vp[2]), text=" ".join(q["V"][ids[v]] for v in range(k, l + 1))))
    keep = []
    for v in sorted(out, key=lambda v: -(v["n"] * (1 - 2 * v["err"]))):
        twin = next((o for o in keep if min(o["b"], v["b"]) - max(o["a"], v["a"]) >= min(o["b"] - o["a"], v["b"] - v["a"]) * .5), None)
        if twin is None:
            keep.append(dict(v, also=[]))
        elif v["book"] != twin["book"] and v["book"] not in twin["also"]:
            twin["also"].append(v["book"])
    name = lambda b: dict(ar=q["books"][b]["ar"], en=q["books"][b]["en"])
    return [dict(v, book=name(v["book"]), also=[name(b) for b in v["also"]]) for v in sorted(keep, key=lambda v: v["a"])]


def test(seconds=45):
    import random
    from .finds import spoil
    q, rng, t0 = _load(), random.Random(3), time.time()
    A, n = defaultdict(lambda: [0, 0]), 0
    other = [w for w in open(ROOT / "data/hadith/other.txt", encoding="utf-8").read().split()] if (DIR / "other.txt").exists() else [q["V"][i] for i in np.random.RandomState(1).randint(0, len(q["V"]), 4000)]
    while time.time() - t0 < seconds * .7:
        k, m = rng.randrange(len(q["ids"]) - 80), rng.choice((12, 20, 40))
        W = [q["V"][i] for i in q["ids"][k:k + m]]
        if sum(skeleton(w) not in STOCK and skeleton(w) not in q["common"] and len(skeleton(w)) > 2 for w in W) < 6:
            continue
        for r in (0, .1, .2):
            p = spoil(" ".join(other[:40] + W + other[40:80]), r, rng).split()
            ok = any(v["b"] >= 40 and v["a"] < 40 + m for v in look(p))
            A[m, r][0] += ok
            A[m, r][1] += 1
    for k in sorted(A):
        print(f"{k[0]} words, {k[1]:.0%} of letters spoiled: found {A[k][0] / A[k][1]:.0%} of {A[k][1]}")
    bad = seen = 0
    while time.time() - t0 < seconds:
        i = rng.randrange(len(q["ids"]) - 400)
        W = [q["V"][x] for x in q["ids"][i:i + 400]]
        rng.shuffle(W)
        bad += len(look(W))
        seen += 400
    print("false in shuffled hadith words:", bad, "in", seen, "words")


if __name__ == "__main__":
    {"build": build, "test": test}[(sys.argv + ["test"])[1]]()

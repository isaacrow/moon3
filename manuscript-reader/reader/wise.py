"""What a page is about, who is named on it, and what scholars said of the hadith quoted there.

python -m reader.wise build     the people and narrators of the typed books (OpenITI) into data/people.db, once
python -m reader.wise test      find people again among names, and look for false ones

The language model writes the summary only. People, narrators and rulings stand in named books, with volume and page.
Where a name fits more than one person nothing is said, and no ruling on a hadith is ever worked out here.
"""
import json
import re
import sqlite3
import sys
import zipfile
from collections import Counter, defaultdict

from . import ROOT
from .text import skeleton

DB, SRC = ROOT / "data/people.db", ROOT / "data/public/openiti-texts/texts.zip"
BOOKS = [("who", "KhayrDinZirikli.Aclam.Shamela0012286", "الأعلام، الزركلي", "al-A'lam, al-Zirikli"),
         ("said", "0450Najashi.Rijal.Shia002931", "رجال النجاشي", "Rijal al-Najashi"),
         ("said", "0726CallamaHilli.KhulasatAqwal.Shia002940", "خلاصة الأقوال، العلامة الحلي", "Khulasat al-aqwal, al-Allama al-Hilli"),
         ("said", "0852IbnHajarCasqalani.TaqribTahdhib.JK000121", "تقريب التهذيب، ابن حجر", "Taqrib al-tahdhib, Ibn Hajar")]
VERDICT = re.compile(r"(?<!\w)(?:(?:غير|ليس|لا)\s+(?:بثقة|ثقة|يوثق)|لم\s+يوثق|ثقتان|ثقات|ثقة(?:\s+(?:ثقة|ثبت|عين|صدوق|حافظ|جليل|فقيه|عابد|متقن|إمام|فاضل|معتمد|مأمون))?|صدوق(?:\s+(?:يخطئ|يخطىء|يهم|ربما\s+(?:وهم|أخطأ)|سيئ\s+الحفظ|له\s+أوهام))?|"
                     r"ضعيف(?:\s+جدا)?|متروك|مجهول(?:\s+الحال)?|مقبول|كذاب|لين\s+الحديث|مستور|لا\s+بأس\s+به|ليس\s+به\s+بأس)(?!\w)")
BIN, KIN = {"بن", "ابن"}, {"ابو", "ابي", "ابا", "ام"}
# names by which one person alone is meant -> his name in al-A'lam
KNOWN = {"ثقة الإسلام الكليني": "محمد بن يعقوب 329", "الكليني": "محمد بن يعقوب 329", "الشيخ الصدوق": "محمد بن علي 381", "الشيخ المفيد": "محمد بن محمد 413", "شيخ الطائفة": "محمد بن الحسن 460", "الشيخ الطوسي": "محمد بن الحسن 460",
         "الشريف المرتضى": "علي بن الحسين 436", "الشريف الرضي": "محمد بن الحسين 406", "العلامة الحلي": "الحسن بن يوسف 726", "المحقق الحلي": "جعفر بن الحسن 676", "الشهيد الأول": "محمد بن مكي 786", "الشهيد الثاني": "زين الدين بن علي 966",
         "المحقق الكركي": "علي بن الحسين 940", "الزمخشري": "محمود بن عمر 538", "البيضاوي": "عبد الله بن عمر 685", "التفتازاني": "مسعود بن عمر 793", "سعد الدين التفتازاني": "مسعود بن عمر 793", "السكاكي": "يوسف بن أبي بكر 626", "سيبويه": "عمرو بن عثمان 180",
         "ابن الحاجب": "عثمان بن عمر 646", "ابن سينا": "الحسين بن عبد الله 428", "الغزالي": "محمد بن محمد 505", "الفخر الرازي": "محمد بن عمر 606", "نصير الدين الطوسي": "محمد بن محمد 672", "الفيروزآبادي": "محمد بن يعقوب 817", "ابن خلكان": "أحمد بن محمد 681",
         "الطبرسي": "الفضل بن الحسن 548", "الراغب الأصفهاني": "الحسين بن محمد 502", "الجلال السيوطي": "عبد الرحمن بن أبي بكر 911", "السيوطي": "عبد الرحمن بن أبي بكر 911", "بهاء الدين العاملي": "محمد بن حسين 1031", "الشيخ البهائي": "محمد بن حسين 1031", "ابن هشام الأنصاري": "عبد الله بن يوسف 761"}
# the Imams are named, never graded as narrators
IMAMS = {"علي بن أبي طالب": ("الإمام علي بن أبي طالب", 40), "الحسن بن علي بن أبي طالب": ("الإمام الحسن بن علي", 50), "الحسين بن علي بن أبي طالب": ("الإمام الحسين بن علي", 61),
         "علي بن الحسين بن علي بن أبي طالب": ("الإمام علي بن الحسين السجاد", 95), "محمد بن علي بن الحسين بن علي": ("الإمام محمد بن علي الباقر", 114), "محمد بن علي الباقر": ("الإمام محمد بن علي الباقر", 114),
         "جعفر بن محمد بن علي بن الحسين": ("الإمام جعفر بن محمد الصادق", 148), "جعفر بن محمد الصادق": ("الإمام جعفر بن محمد الصادق", 148), "موسى بن جعفر بن محمد بن علي": ("الإمام موسى بن جعفر الكاظم", 183), "موسى بن جعفر الكاظم": ("الإمام موسى بن جعفر الكاظم", 183),
         "علي بن موسى بن جعفر": ("الإمام علي بن موسى الرضا", 203), "علي بن موسى الرضا": ("الإمام علي بن موسى الرضا", 203), "محمد بن علي بن موسى": ("الإمام محمد بن علي الجواد", 220), "محمد بن علي الجواد": ("الإمام محمد بن علي الجواد", 220),
         "علي بن محمد بن علي بن موسى": ("الإمام علي بن محمد الهادي", 254), "علي بن محمد الهادي": ("الإمام علي بن محمد الهادي", 254), "الحسن بن علي بن محمد بن علي": ("الإمام الحسن بن علي العسكري", 260), "الحسن بن علي العسكري": ("الإمام الحسن بن علي العسكري", 260)}
_c = {}


def bare(w):
    s = skeleton(w)
    return s


def plain(s):
    s = re.sub(r"Page[VB]\w+|ms\d+|@\w+@?|~~|#|%~%", " ", s)
    return re.sub(r"\s+", " ", re.sub(r"\(\d\)", " ", s)).strip()


def name_of(words):
    """The parts of a name: ism, father, grandfather ..., and what else it is known by. words: skeletons
    -> (["محمد", "يعقوب", "اسحاق"], {"الكليني", "ابوجعفر"}, how many words were used)"""
    line, other, i, n = [], set(), 0, len(words)

    def one(i):
        """one given name; "عبد الله" and "ابو جعفر" are one"""
        if i + 1 < n and words[i] in ("عبد", "عبيد") or i + 1 < n and words[i] in KIN:
            return ("ابو" if words[i] in KIN and words[i] != "ام" else words[i]) + words[i + 1], i + 2
        if i + 1 < n and words[i + 1] == "الدين":                    # Zayn al-Din
            return words[i] + words[i + 1], i + 2
        return words[i], i + 1
    if not n:
        return line, other, 0
    a, i = one(0)
    line.append(a)
    while i + 1 < n and words[i] in BIN:
        a, i = one(i + 1)
        line.append(a)
    while i < n and len(line) > 1:                                   # al-Kufi, Abu Ja'far
        if words[i].startswith("ال") and len(words[i]) > 4:
            other.add(words[i])
            i += 1
        elif words[i] in ("ابو", "ابي", "ابا") and i + 1 < n:
            other.add("ابو" + words[i + 1])
            i += 2
        else:
            break
    return line, other, i


def entries(kind, s):
    """[(name as printed, text, volume, page)]"""
    marks = [(m.start(), int(m[1]), int(m[2])) for m in re.finditer(r"PageV(\d+)P(\d+)", s)]
    at, out = 0, []
    for m in re.finditer(r"^### \$+ (.*?)(?=^### |\Z)", s, re.M | re.S):
        while at < len(marks) and marks[at][0] < m.start():
            at += 1
        vp = marks[at][1:] if at < len(marks) else (0, 0)
        out.append((m[1], *vp))
    return out


def died(t):
    """al-A'lam gives (birth - death ه = ...)"""
    m = re.search(r"\(\s*([\d.؟? ]*)\s*-\s*(?:نحو |بعد |قبل )?(\d{1,4})\s*ه", t[:260])
    return int(m[2]) if m else None


def build():
    c = sqlite3.connect(DB.with_suffix(".part"))
    c.executescript("""drop table if exists person; drop table if exists alias;
                       create table person(id integer primary key, src int, name text, line text, other text, died int, text text, verdict text, volume int, page int, pair text);
                       create table alias(name text, id int)""")
    n = Counter()
    with zipfile.ZipFile(SRC) as z:
        for src, (kind, want, _, _) in enumerate(BOOKS):
            f = next(x for x in z.namelist() if want in x and not x.endswith((".yml", "/", ".md")))
            s = z.read(f).decode("utf-8", "replace")
            s = s[s.find("#META#Header#End#") + 17:]
            for e, v, p in entries(kind, s):
                head = plain(e.split("\n", 1)[0])
                t = plain(e)
                if kind == "who":
                    if " = " in head and "(" not in t[len(head):len(head) + 5]:
                        continue                                     # "see under"
                    body = plain(e.split("\n", 1)[1]) if "\n" in e else ""
                    if not (y := died(body)) and "ه" not in body[:60]:
                        continue
                    body = re.sub(r"[-–(]\s*(?:ويقال|أو|وقيل)\s*:?\s*\w+\s*[-–)]", "", body)
                    m = re.search(r"\)\s*(.{4,200}?)\s*:\s*(.+)", body, re.S)
                    if not m:
                        continue
                    name, text, verdict = m[1].strip(" .،"), m[2], None
                else:
                    t = re.sub(r"^[\d\s\-–.]+", "", t)
                    m = VERDICT.search(t[:420])
                    name, y, text, verdict = re.split(r"[،,.:]|\sله\s|\sثقة|\sضعيف|\sصدوق|\sمجهول|\sمقبول|\sمن ال", t[:260])[0], None, t, re.sub(r"\s+", " ", m[0]) if m else None
                W = [bare(w) for w in re.findall(r"[\u0621-\u0652\u0670-\u06d3]+", re.sub(r"[،,]", " ", name))]
                line, other, _ = name_of(W)
                if len(line) < 2:
                    continue
                other |= {w for w in W if w.startswith("ال") and len(w) > 4} | {"ابو" + b for a, b in zip(W, W[1:]) if a in ("ابو", "ابي", "ابا")}
                text = text if len(text) < 230 else text[:230].rsplit(" ", 1)[0] + "…"
                c.execute("insert into person(src,name,line,other,died,text,verdict,volume,page,pair) values(?,?,?,?,?,?,?,?,?,?)",
                          (src, name[:120], " ".join(line), " ".join(sorted(other)), y, text, verdict, v, p, " ".join(line[:2])))
                n[src] += 1
    c.execute("create index pair on person(pair)")
    for a, who in KNOWN.items():
        name, y = who.rsplit(" ", 1)
        L = name_of([bare(w) for w in name.split()])[0]
        R = [i for i, l in c.execute("select id,line from person where src=0 and died=? and pair=?", (int(y), " ".join(L[:2])))]
        last = bare(a.split()[-1])
        if len(R) > 1:
            R = [i for i in R if last in c.execute("select other from person where id=?", (i,)).fetchone()[0].split()] or R
        R = R or [i for i, o in c.execute("select id,other from person where src=0 and died=?", (int(y),)) if last in o.split()]
        if len(R) == 1:
            c.execute("insert into alias values(?,?)", (" ".join(bare(w) for w in a.split()), R[0]))
        else:
            print("not settled:", a, len(R))
    c.commit()
    c.close()
    DB.with_suffix(".part").replace(DB)
    print({BOOKS[k][3]: v for k, v in n.items()}, f"{DB.stat().st_size / 1e6:.0f} MB")


def ready():
    return DB.exists()


def fits(line, other, r):
    """Does the name on the page name this person? -> how many parts agree, 0 if one speaks against it"""
    L, O = r["line"].split(), set(r["other"].split())
    k, same = min(len(line), len(L)), len(other & O)
    if line != L and k < 4 and not (other & O) - _c.get("wide", set()):      # "of Kufa" is half the narrators
        return 0
    if line[:k] != L[:k]:
        return 0
    if k < 4 and same < (2 if len(line) > len(L) else 1):            # three common names in a row are many people
        return 0
    return k + same - (.5 if other - O else 0)


def people(words):
    """words of the page in order -> [dict(a, b, said, who, says)]: people whose name fits one person only"""
    if not ready():
        return []
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    if "alias" not in _c:
        _c["imams"] = [(name_of([bare(w) for w in k.split()])[:2], v) for k, v in IMAMS.items()]
        _c["wide"] = {w for w, n in Counter(w for o, in c.execute("select other from person") for w in o.split()).items() if n > 60}
        _c["alias"] = {tuple(a.split()): i for a, i in c.execute("select name,id from alias")}
    S, out, i = [bare(re.sub(r"[^\u0621-\u0652\u0670-\u06d3]", "", w)) for w in words], [], 0
    show = lambda r: dict(name=r["name"], died=r["died"], text=r["text"], verdict=r["verdict"], volume=r["volume"], page=r["page"], book=dict(ar=BOOKS[r["src"]][2], en=BOOKS[r["src"]][3]))
    while i < len(S):
        hit = next(((n, _c["alias"][tuple(S[i:i + n])]) for n in (3, 2, 1) if tuple(S[i:i + n]) in _c["alias"]), None)
        if hit:
            out.append(dict(a=i, b=i + hit[0] - 1, who=show(c.execute("select * from person where id=?", (hit[1],)).fetchone()), says=[]))
            i += hit[0]
            continue
        line, other, used = name_of(S[i:i + 16])
        imam = next((v for (l, o), v in _c["imams"] if line[:len(l)] == l and (o <= other if o else True)), None)
        if imam:
            out.append(dict(a=i, b=i + used - 1, who=dict(name=imam[0], died=imam[1], text="", verdict=None, volume=0, page=0, book=None), says=[]))
            i += used
            continue
        if len(line) < 2 or len(line) + len(other) < 3:
            i += 1
            continue
        best = defaultdict(list)
        for r in c.execute("select * from person where pair=?", (" ".join(line[:2]),)):
            if (v := fits(line, other, r)) >= 3:
                best[r["src"]].append((v, r))
        one = {}
        for src, R in best.items():
            top = max(v for v, _ in R)
            R = [r for v, r in R if v == top]
            if len(R) == 1:
                one[src] = R[0]
        if one:
            who = one.get(0)
            says = [show(r) for s, r in sorted(one.items()) if s and r["verdict"]]
            if who is not None or says:
                out.append(dict(a=i, b=i + used - 1, who=show(who) if who is not None else None, says=says))
        i += max(used, 1)
    seen, keep = {}, []
    for p in out:
        k = (p["who"] or p["says"][0])["name"]
        if k in seen:
            seen[k]["more"] = seen[k].get("more", 0) + 1
        else:
            seen[k] = p
            keep.append(p)
    return keep


# ---------------------------------------------------------------- what is said of a hadith
RULED = re.compile(r"(?:هذا\s+)?حديث(?:\s+\w+){0,5}?\s+((?:حسن|صحيح|غريب|ضعيف|منكر|مضطرب|مرسل|ليس\s+إسناده\s+بالقوي|ليس\s+إسناده\s+بذاك|ليس\s+إسناده\s+بمتصل)(?:\s+(?:حسن|صحيح|غريب|جدا))*)")


def ruling(x):
    """x: one hadith from hadith.look -> what a named scholar says of it, or None"""
    from . import hadith
    en = x["book"]["en"]
    if en in ("Sahih al-Bukhari", "Sahih Muslim"):
        return dict(kind="sahih", by=x["book"], text=None)
    if b := next((b for b in x.get("also", []) if b["en"] in ("Sahih al-Bukhari", "Sahih Muslim")), None):
        return dict(kind="sahih", by=b, text=None)
    if en != "Sunan al-Tirmidhi" or "end" not in x:
        return None
    q = hadith._load()
    W = [q["V"][q["ids"][i]] for i in range(x["end"] + 1, min(x["end"] + 160, len(q["ids"])))]
    # al-Tirmidhi speaks as "Abu Isa" after the hadith and before the next chain of narrators
    stop = next((i for i, w in enumerate(W) if skeleton(w) in ("حدثنا", "اخبرنا") and i > 0), len(W))
    m = RULED.search(" ".join(W[:stop]))
    own = " ".join(W[:stop])
    k = re.search(r"(?:قال\s+)?أبو\s+عيسى", own)
    return dict(kind="tirmidhi", by=x["book"], text=re.sub(r"\s+", " ", m[1])) if m and k and m.start() >= k.start() and m.start() - k.start() < 160 else None


# ---------------------------------------------------------------- what the page is about
ASK = {"ar": "أنت خبير بالمخطوطات العربية. هذا نص صفحة مخطوطة قرأه الحاسوب، وفيه أخطاء قراءة، وكل سطر مرقم. اعتمد على النص وحده ولا تضف شيئاً من عندك، ولا تحكم على صحة أي حديث. اكتب بالعربية الفصحى:\n"
             "topic: موضوع الصفحة في جملة واحدة\nsummary: ما تقوله الصفحة في جملتين أو ثلاث متصلة، لا على هيئة نقاط\npoints: من ثلاث إلى خمس نقاط مختلفة، كل نقطة جملة تامة، ومعها line رقم السطر الذي أُخذت منه",
       "en": "You are an expert on Arabic manuscripts. This is the text of a manuscript page read by a computer, with reading errors; every line is numbered. Use this text alone, add nothing of your own, and never judge whether a hadith is authentic. Write in English:\n"
             "topic: what the page is about, in one sentence\nsummary: what the page says, in two or three flowing sentences, not as a list\npoints: three to five different points, each a full sentence, with line, the number of the line it was taken from"}
FORM = dict(type="object", required=["topic", "summary", "points"], properties=dict(
    topic=dict(type="string"), summary=dict(type="string"),
    points=dict(type="array", maxItems=5, items=dict(type="object", required=["text", "line"], properties=dict(text=dict(type="string"), line=dict(type="integer"))))))


def told(text, numbers):
    """The model's form -> topic, summary, points. A point without a line of this page, or said twice, is left out."""
    try:
        d = json.loads(text)
    except ValueError:                                               # cut off in the middle
        return dict(unclear=True, topic="", summary="", points=[])
    if len(d.get("summary", "")) < 15:
        return dict(unclear=True, topic="", summary="", points=[])
    points, seen = [], []
    for p in d.get("points", []):
        t, W = p["text"].strip(" -*."), {skeleton(w) for w in p["text"].split()}
        if p["line"] in numbers and len(W) > 2 and not any(len(W & o) > .7 * min(len(W), len(o)) for o in seen):
            seen.append(W)
            points.append(dict(text=t, lines=[p["line"]]))
    tidy = lambda s: re.sub(r"\s+", " ", re.sub(r"\[\d+\]|[\u2e80-\u9fff\uff00-\uffef]+", "", s)).strip(" -*")
    return dict(unclear=False, topic=tidy(d["topic"]), summary=tidy(d["summary"]), points=points[:5])


def so_far(text):
    """The topic and the summary out of a form that is still being written, so that they can be read as they come"""
    out = {}
    for k in ("topic", "summary"):
        if m := re.search(rf'"{k}"\s*:\s*"((?:[^"\\]|\\u[0-9a-fA-F]{{4}}|\\[^u])*)', text):
            out[k] = json.loads(f'"{m[1]}"', strict=False)
    return out


def about(lines, lang="ar", gpu=True, title=""):
    """lines: [(number, text)] -> events: how far, then the parts"""
    import requests
    from . import ask
    have = ask.wake()
    if not have:
        yield dict(error="The language model (Ollama) is not running, so there is no summary.")
        return
    if sum(len(t.split()) for _, t in lines) < 25:                   # too little was read for a summary to be honest
        yield dict(about=dict(unclear=True, topic="", summary="", points=[]))
        return
    model, text = ask.MODEL if ask.MODEL in have else next((m for m in have if "vl" not in m), have[0]), ""
    page = "\n".join(f"[{n}] {t}" for n, t in lines)[:5200]
    if title:
        page = ("الكتاب بحسب الفهرس: " if lang == "ar" else "The book, according to the catalogue: ") + title[:200] + "\n\n" + page
    o = dict(temperature=.1, num_predict=700, num_ctx=ask.CONTEXT, **({} if gpu else dict(num_gpu=0, num_thread=6)))
    with requests.post(ask.OLLAMA + "/api/chat", json=dict(model=model, messages=[dict(role="system", content=ASK[lang]), dict(role="user", content=page)],
                                                           format=FORM, options=o, stream=True, keep_alive=ask.KEEP), stream=True, timeout=600) as r:
        if r.status_code != 200:
            raise ValueError("The language model could not start: " + r.text[:200])
        for l in r.iter_lines():
            if l:
                text += json.loads(l).get("message", {}).get("content", "")
                yield dict(piece=len(text), sofar=so_far(text))
    yield dict(about=told(text, {n for n, _ in lines}))


def test():
    import random
    rng, c = random.Random(4), sqlite3.connect(DB)
    R = c.execute("select name,line,other,src from person where src=0").fetchall()
    ok = no = 0
    for n, line, other, _ in rng.sample(R, 400):
        got = people(("قال الشيخ " + n + " في كتابه").split())
        ok += any(p["who"] and p["who"]["name"] == n for p in got)
        no += any(p["who"] and p["who"]["name"] != n for p in got)
    print(f"names of al-A'lam: found {ok} of 400, taken for someone else {no}")
    words = [w for l in sqlite3.connect(ROOT / "data/readings.db").execute("select text from line where conf>.8 order by random() limit 4000") for w in l[0].split()]
    rng.shuffle(words)
    print("in", len(words), "shuffled words:", len(people(words)), "people")


if __name__ == "__main__":
    {"build": build, "test": test}[(sys.argv + ["test"])[1]]()

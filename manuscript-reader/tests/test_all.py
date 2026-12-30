"""python -m tests.test_all     Quick checks on made-up data; never touches the real corrections."""
import json
import random
import sys
import tempfile
import time
import zipfile
import io
import xml.dom.minidom
from pathlib import Path

import numpy as np

from reader import books, library, train
from reader.text import cer, distance, skeleton, visual


ROOT = Path(__file__).resolve().parents[1]


def test_link_goes_to_discord():
    """The link reaches the channel once per new address, and the webhook never shows up in a message or on the disk"""
    from reader import outside as o
    hook, sent = "https://discord.com/api/webhooks/123/" + "a" * 40, []

    class R:
        close = lambda s: None
    old, was, now = (o.FILE, o.urllib.request.urlopen), dict(o._hands), dict(o.now)
    o.FILE = Path(tempfile.mkdtemp()) / "outside.json"
    o.urllib.request.urlopen = lambda q, timeout=0: (sent.append((q.full_url, json.loads(q.data)["content"])), R())[1]
    try:
        o._hands.clear()
        o.now.update(url=None, key=None)
        try:
            o.set_hook("https://evil.example/api/webhooks/123/" + "a" * 40)
            raise AssertionError("a strange address was taken")
        except ValueError:
            pass
        o.set_hook(hook)
        assert len(sent) == 1 and "a" * 40 not in o.FILE.read_text() and o.state()["discord"]
        o.now.update(url="https://x-y.trycloudflare.com", key="KEY")
        o._tell(o._run["gen"])
        for _ in range(50):
            if len(sent) > 1:
                break
            time.sleep(.05)
        assert len(sent) == 2 and sent[1][0] == hook and "https://x-y.trycloudflare.com/k/KEY" in sent[1][1]
    finally:
        o.FILE, o.urllib.request.urlopen = old
        o._hands.update(was)
        o.now.update(now)


def test_voice_and_broadcast():
    """What is read aloud has no numbers of passages; a talk is cut into turns and unsupported turns are marked"""
    from reader import ask, voice
    assert voice.clean("أوله: الحمد لله [2] ... سنة 712 هـ. **نعم** [1, 3]") == "أوله: الحمد لله. سنة 712 هجرية نعم"
    assert voice.clean("النسخة MS2905: تاريخها 1042 هـ؛ 26×15.8 سم (MS454، MS12.2)") == "وفي نسخة: تاريخها 1042 هجرية، 26 في 15.8 سنتيمتر"
    assert voice.tongue("الحمد لله رب العالمين") == "ar" and voice.tongue("In the name of God") == "en"
    import requests
    turns = [dict(speaker="سارة", text="مرحباً بكم، ما هذا الكتاب؟"), dict(speaker="طارق", text="هذا كتاب المطول للتفتازاني في البلاغة العربية."), dict(speaker="طارق", text="انتشر في الصين واليابان وأمريكا انتشاراً عظيماً.")]
    raw = json.dumps(turns, ensure_ascii=False)

    class R:
        raise_for_status = lambda s: None
        iter_lines = lambda s: [json.dumps(dict(message=dict(content=raw[i:i + 7]))).encode() for i in range(0, len(raw), 7)]
    old, requests.post = requests.post, lambda *a, **k: R()
    try:
        got = list(voice.talk("المطول", "كتاب المطول تأليف سعد الدين التفتازاني، موضوعه البلاغة العربية، نسخه عبد القادر سنة 1042.", "ar"))
    finally:
        requests.post = old
    assert [g["text"] for g in got] == [t["text"] for t in turns] and [g["ok"] for g in got] == [None, True, False], got
    assert ask.verify("1. قال المؤلف الحمد لله رب العالمين [1].", [dict(text="الحمد لله رب العالمين قال المؤلف")])[0]["ok"]


def test_vowels_for_the_ear():
    """Marks are added for the voice; numbers, signs and marks that stood there stay"""
    import re
    from reader import vowels
    if not vowels.ready():
        return
    t = "وفي نسخة: كتب محمد بن علي الكتاب سنة 1228، (وهو) كتابٌ في النحو؟"
    m = vowels.add(t)
    assert re.sub(f"[{vowels.SIGN}]", "", m) == re.sub(f"[{vowels.SIGN}]", "", t) and "كِتَابٌ" in m and "1228" in m
    assert len(re.findall(f"[{vowels.SIGN}]", m)) > 25 and vowels.add("abc 12.") == "abc 12."


def test_map_of_a_page():
    """Strokes go to their letters, a dot goes whole to a letter that has dots, what no line claims is shown"""
    from PIL import Image, ImageDraw
    from reader import shapes
    im = Image.new("RGB", (900, 600), (236, 226, 200))
    d = ImageDraw.Draw(im)
    for x in (300, 420, 540):
        d.line((x, 130, x + 60, 130), fill=(20, 18, 16), width=9)
    d.ellipse((322, 152, 334, 164), fill=(20, 18, 16))
    d.line((200, 430, 260, 480), fill=(20, 18, 16), width=9)
    line = dict(n=0, base=[[290, 135], [610, 135]], poly=[[290, 90], [610, 90], [610, 175], [290, 175]],
                letters=[["ا", .78, .95, .9, 0], ["و", .42, .58, .5, 0], ["ب", .05, .2, .8, 1]])
    r = shapes.trace(im, (900, 600), [line])
    by = {x["c"]: x for x in r["letters"]}
    assert set(by) == {"ا", "و", "ب"} and by["ب"]["w"] == 1 and by["ب"]["box"][3] > 160, r["letters"]
    assert by["ب"]["d"].count("M") == 2 and [s["kind"] for s in r["shapes"]] == ["unread"], r["shapes"]


def test_scribes_words():
    """A text is written with one hand's words first, missing words from their parts, and what nobody wrote is said"""
    import io
    import tempfile
    from pathlib import Path
    from PIL import Image
    from reader import scribe
    assert scribe.parts("قارئ") == ["قا", "ر", "ئ"] and scribe.plain("«العِلْم،") == "العلم"
    old = scribe.STOCK
    with tempfile.TemporaryDirectory() as t:
        try:
            scribe.STOCK = Path(t) / "s.db"
            c, f = scribe.connect(), io.BytesIO()
            Image.new("L", (30, 40), 230).save(f, "PNG")
            for p, w in (("a", "قال"), ("b", "قال"), ("a", "قا"), ("a", "ر"), ("a", "ئ"), ("b", "كتاب")):
                c.execute("insert into cut(script,t,page,line,base,pen,scale,ink) values('naskh',?,?,0,30,8,1,?)", (w, p, f.getvalue()))
            c.executemany("insert into hand values(?,'naskh',9,8,1,30,.8)", [("a",), ("b",)])
            c.commit()
            r = scribe.write("قال قارئ كتاب ظظظ", "naskh")
            c.close()
            assert [w["how"] for w in r["words"]] == ["whole", "parts", "whole", "none"] and r["page"] == "a", r["words"]
            assert len(r["words"][1]["bits"]) == 3 and r["words"][0]["own"] and not r["words"][2]["own"]
            assert scribe.write("قال", "ruqah")["words"][0]["how"] == "none"
            c = scribe.connect()                                     # a letter another script lends, and only when asked
            c.execute("insert into cut(script,t,page,line,base,pen,scale,ink) values('ruqah','ق','r',0,30,8,1,?)", (f.getvalue(),))
            c.execute("insert into hand values('r','ruqah',9,8,1,30,.8)")
            c.commit()
            assert scribe._write(c, "قر", "ruqah", 0, 9)["words"][0]["how"] == "none"
            w = scribe._write(c, "قر رر", "ruqah", 0, 9, True)["words"]
            c.close()
            assert [x["how"] for x in w] == ["none", "parts"] and w[1]["lent"], w
        finally:
            scribe.STOCK = old


def test_letters_joined_into_a_word():
    """Two scribes' pieces are joined where the pen went on, and dots stay whole"""
    import numpy as np
    from reader import scribe
    a = np.zeros((60, 80), np.float32)
    a[38:44, 5:75] = 1                                               # one long stroke
    a[20:26, 37:43] = 1                                              # a dot right over the cut
    r, l, y = scribe.split_at(a, 40, 40)
    assert abs(y - 40.5) < 1 and abs(r[0].sum() + l[0].sum() - a.sum()) < 1
    assert (r[0][20:26].sum() == 0) != (l[0][20:26].sum() == 0)
    b, base = scribe.beside([(a, 40), (a[:50], 30)])
    assert base == 40 and b.shape == (60, 176) and scribe.whole((7).to_bytes(8, "little")) == 7


def test_last_letter_taken_off():
    """The last letter of a word comes off with its dots and without a neighbour's crumbs"""
    import numpy as np
    from reader import scribe
    a = np.zeros((70, 120), np.float32)
    a[20:50, 70:110] = 1                                             # the word before it
    a[30:50, 20:42] = 1                                              # the letter
    a[18:23, 26:36] = 1                                              # its dots
    a[66:70, 22:26] = 1                                              # a crumb
    rest, l = scribe.ending(a, 56)
    assert rest[:, 70:110].sum() == 1200 and rest[:, :60].sum() == 0
    k = scribe.only(l, "ة", 7)
    assert k[30:50, 20:42].all() and k[18:23, 26:36].all() and k[66:].sum() == 0
    assert scribe.only(l, "ه", 7)[18:23].sum() == 0 and scribe.ending(a[:, 60:], 5) is None


def test_ornaments_for_create():
    """Every headpiece, border and rosette offered in Create is there, cut from a page of the collection"""
    import json
    import re
    from reader.core import ROOT
    P = json.loads((ROOT / "tools/art.json").read_text())
    js = (ROOT / "app/make.js").read_text(encoding="utf-8")
    want = re.findall(r"'([hb]\d)'", js[js.index("const HEADS="):js.index("mkArt={}")]) + ["r1"]
    assert len(want) == 15 and set(want) == set(P)
    for n in want:
        assert (ROOT / f"app/art/{n}.jpg").is_file() and (ROOT / f"app/art/{n}_s.jpg").is_file()


def test_search_knows_the_usual_slips():
    """A letter taken for its twin costs less than one that looks nothing like it"""
    from reader import ask, library
    from reader.books import codes
    S = library.slips()[0]
    k = lambda x: codes(x)[0][0]
    if library.SLIPS.exists():
        assert S[k("ز"), k("ر")] < .6 < S[k("ز"), k("م")] and S[k("ق"), k("ف")] < .6
    assert ask.sense("2 34 5 6 7 2 8 3 / 2 9") < .1 < .9 < ask.sense("قال الشيخ رحمه الله تعالى")


def test_letters():
    assert skeleton("الحَمْدُ لِلّٰهِ") == "الحمدلله"
    assert skeleton("مؤمن ى ة أإآ") == skeleton("مومن ي ه ااا")
    assert visual("بسم") == "مسب" and distance("كتاب", "كتب") == 1 and cer("", "ا") == 1


def test_book_codes_match_skeleton():
    s = "وَقَالَ الشَّيْخُ PageV01P012 (٣) رحمه ms12 الله"
    c, i = books.codes(s)
    assert len(c) == len(skeleton("وقال الشيخ رحمه الله")) and s[i[0]] == "و" and (c > 0).all() and c.max() < 30


def test_fit_finds_place():
    r = np.random.default_rng(1)
    for _ in range(30):
        b = r.integers(1, 29, 900).astype(np.uint8)
        at, n = int(r.integers(50, 700)), int(r.integers(20, 60))
        a = b[at:at + n].copy()
        for k in r.choice(n - 4, 3, replace=False) + 2:
            a[k] = a[k] % 28 + 1
        cost, f, l, gap = books._fit(a, b)
        assert cost == 3 and f == at and l == at + n - 1, (cost, f, at, l)


def test_search_and_corrections():
    keep = {k: getattr(library, k) for k in ('READ', 'CJ', 'CB', 'SKIP', 'ROOT', 'PACK')}
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        from reader import index
        index.DB = library.READ = t / "r.db"
        library.CJ, library.CB, library.SKIP, library.ROOT, library.PACK = t / "corrections.jsonl", t / "corrections.bin", t / "s.json", t, t
        train.PACK = t
        c = index.connect()
        rows = [("a", 0, "بسم الله الرحمن الرحيم"), ("a", 1, "الحمد لله رب العالمين"), ("b", 0, "قال الشيخ الامام"), ("c", 0, "الحمد للة رب العالمين")]
        c.executemany("insert into line values(?,?,?,?,?,?)", [(p, n, x, skeleton(x), .7, "[]") for p, n, x in rows])
        c.commit(), c.close()
        library._c.clear()
        got, n = library.find("الحمد لله رب العالمين")
        assert n == 2 and got[0][0] == "a" and got[0][1] == 1 and got[0][3] == 0, got
        assert library.find("الحمد لله رب العالمبن")[1] == 2                    # one wrong letter still finds both
        assert library.find("الرحيم الحمد")[0][0][1] == 0                         # runs over the end of a line
        assert library.find("ظظظغغغضضضخخخ")[1] == 0 and library.find("ا") == ([], 0)
        # save, change, take back
        library.correct("a", 1, "نص اول", "train", b"JPEG1", 400)
        library.correct("a", 1, "نص ثان", "train", b"JPEG2", 400)
        library.correct("b", 0, "شيء اخر", "test", b"JPEG3", 400)
        assert library.corrections() == {("a", 1): "نص ثان", ("b", 0): "شيء اخر"}
        rows = train.load("corrections", "train")
        assert [r["t"] for r in rows] == ["نص ثان"]
        f = open(library.CB, "rb")
        f.seek(rows[0]["o"])
        assert f.read(rows[0]["s"]) == b"JPEG2"
        f.close()
        assert library.find("نص ثان")[1] == 1                                     # search sees the corrected words
        library.correct("a", 1, "", "train", b"JPEG1", 400)
        assert library.corrections("a") == {} and train.load("corrections", "train") == []
        z = list((t / "backups").glob("*.zip"))
        assert len(z) == 1 and zipfile.ZipFile(z[0]).testzip() is None
        # a corrected line replaces its automatic label
        json_line = lambda n: json.dumps(dict(o=0, s=1, w=900, t="كلمة", split="train", page="a", line=n)) + "\n"
        (t / "mine.jsonl").write_text(json_line(1) + json_line(2), encoding="utf-8")
        library.correct("a", 2, "صحيح", "train", b"x", 900)
        assert [r["line"] for r in train.load("mine", "train")] == [1]
        lines = library.worth_checking(dict(a=dict(split="train", script=None), b=dict(split="test", script=None)))
        assert all(x["key"] != "b" for x in lines)                                # held-back pages are never offered
    for k, v in keep.items():
        setattr(library, k, v)
    from reader import index, pack
    index.DB, train.PACK = keep['READ'], pack.PACK
    library._c.clear()


def test_exports():
    p = dict(title="كتاب <أ> & ب", author="", call="MS1", size=[100, 200],
             lines=[dict(n=0, text="نص & <x>", fixed=None, conf=.5, poly=[[0, 0], [9, 0], [9, 9]], base=[[0, 5], [9, 5]])])
    z = zipfile.ZipFile(io.BytesIO(library.as_word(p)))
    assert "نص &amp; &lt;x&gt;" in z.read("word/document.xml").decode()
    xml.dom.minidom.parseString(z.read("word/document.xml"))
    d = xml.dom.minidom.parseString(library.as_page_xml(p, 'a"b.jpg').encode())
    assert d.getElementsByTagName("Unicode")[0].firstChild.data == "نص & <x>"
    assert "نص & <x>" in library.as_text(p)


def test_shelf_words():
    from reader import shelf
    s = "وَقَالَ الشَّيْخُ مؤمنٌ في القرآنِ، سماء ـــ كتاب_جديد"
    assert "".join(shelf.words(s)) == skeleton(s)
    assert shelf.stem("والكتاب") == shelf.stem("كتابه") == "كتاب"
    assert shelf.title("الدراسات_القرانية ج11 (1).pdf") == "الدراسات القرانية ج11"
    L = [f"{i} " + "كلمة " * 30 for i in range(20)]
    got = list(shelf.cut(L))
    assert got[0][0] == 0 and got[-1][1] == 20 and all(b[0] < a[1] for a, b in zip(got, got[1:]))   # nothing skipped
    assert shelf.word_order([".للتوصيف اللغة الحاجة", "سطر", ".زيد يأكل"]) == ["الحاجة اللغة للتوصيف.", "سطر", "يأكل زيد."]
    assert shelf.word_order(["سطر عادي.", "سطر ثان"]) == ["سطر عادي.", "سطر ثان"]
    V = {"الكتاب", "العلماء", "الحديث"}
    back = ["باتكلا ءاملعلا ثيدحلا"] * 5
    assert shelf.better_way_round(back, V)[0][0] == "الحديث العلماء الكتاب"


def test_not_a_stamp():
    import shutil
    from reader import objects
    old = objects.DB
    with tempfile.TemporaryDirectory() as t:
        objects.DB = Path(t) / "o.db"
        shutil.copy(old, objects.DB)
        try:
            cat = {}
            import sqlite3
            c = sqlite3.connect(old)
            for (k,) in c.execute("select page from page").fetchall():
                cat[k] = dict(split="train")
            before = library.stamps(cat)
            x = before[0]
            library.verdict(x["key"], x["box"], "none")
            after = library.stamps(cat)
            same = lambda y: y["key"] == x["key"] and y["box"] == x["box"]
            assert sum(map(same, before)) == 1 and not any(map(same, after)), "still listed"
        finally:
            objects.DB = old


def test_answer_checks():
    from reader import ask
    found = [dict(text="قال الشيخ المفيد ان بيع الثمرة قبل ظهورها لا يجوز عند اصحابنا")]
    v = ask.verify("لا يجوز بيع الثمرة قبل ظهورها [1]. ولد الشيخ المفيد في بغداد سنة ثلاثمائة وثلاثين [1]. جملة بلا مصدر هنا مطلقا.", found)
    assert [x["ok"] for x in v] == [True, False, False], v
    assert ask.refused("لا يوجد") and ask.refused("NONE") and not ask.refused("لا يوجد خلاف بين الفقهاء في جواز بيع الثمرة بعد ظهورها وبدو صلاحها")


def test_uploads_and_filters():
    from PIL import Image
    from reader import server
    before = dict(server.CAT)
    with tempfile.TemporaryDirectory() as t:
        server.UP = Path(t)
        a, b, f = Image.new("RGB", (300, 400), "white"), io.BytesIO(), io.BytesIO()
        a.save(b, "PDF", save_all=True, append_images=[a, a])
        keys = server.upload("my book.pdf", b.getvalue())
        assert len(keys) == 3 == len(list(Path(t).glob("*.jpg"))) and len(set(keys)) == 3
        a.save(f, "PNG")
        assert len(server.upload("../../x y.png", f.getvalue())) == 1 and len(list(Path(t).iterdir())) == 4
        for bad in (b"hello", b""):
            try:
                server.upload("a.jpg", bad)
                assert False
            except ValueError:
                pass
    server.CAT.clear(), server.CAT.update(before)
    r = server.search("", "nastaliq")
    assert r["books"] and all(x["script"] == "nastaliq" for x in r["books"])
    k = next(iter(before))
    assert server.context(k)["details"][0][0] == "Title"
    assert server.library.as_table({"x": dict(before[k], title="=1+1")}).decode("utf-8-sig").splitlines()[1].split(",")[1] == "'=1+1"


def test_pasted_text_finds_its_lines():
    from reader import teach
    T = ["بسم الله الرحمن الرحيم وبه نستعين", "الحمد لله رب العالمين والصلاة على محمد", "وعلى اله الطيبين الطاهرين وبعد فهذا كتاب"]
    read = [(4, "بسم اله الرحمن الرحبم وبه نستعن"), (7, "الحمد لله رب العالمبن والصلاه على محد"), (9, "وعلى اله الطيبن الطاهرين وبعد فهدا كتاب")]
    words, got = teach.place("كلام قبل النص لا صلة له " + " ".join(T) + " وكلام بعده لا صلة له ايضا", read)
    by = {n: " ".join(words[a:b]) for n, a, b, _ in got}
    assert set(by) == {4, 7, 9}, got
    assert "العالمين" in by[7] and "الطاهرين" in by[9], by


def test_added_line_takes_its_place():
    from reader import teach
    L = [dict(base=[[0, y], [100, y]]) for y in (10, 20, 40)] + [dict(base=[[0, 30], [100, 30]], added=True)]
    assert teach.order(L) == [0, 1, 3, 2]
    assert [w for w, *_ in teach.spans([["ا", .9, 1, .9], ["ب", .8, .9, .4], [" ", .75, .8, .9], ["ج", .6, .7, .8]])] == ["اب", "ج"]


def test_lesson_files():
    from reader import lessons
    p = dict(title="x", author="", call="1", size=[1000, 800],
             lines=[dict(n=0, text="نص السطر", fixed=None, conf=.9, poly=[[10, 10], [900, 10], [900, 60], [10, 60]], base=[[10, 50], [900, 50]])])
    pic, size, L = lessons.parse(library.as_page_xml(p, "a.jpg").encode())
    assert pic.endswith("a.jpg") and tuple(size) == (1000, 800) and len(L) == 1 and L[0][2] == "نص السطر", (pic, size, L)


def test_app_files_stay_inside():
    import re
    from reader import server
    src = Path(server.__file__).read_text(encoding="utf-8")
    pat = re.compile(re.search(r'fullmatch\(r"(/\(.*?)", u\.path\)', src).group(1))
    assert all(pat.fullmatch(x) for x in ("/app.js", "/teach.js", "/app.css", "/fonts/ibm-plex-sans-arabic-400-latin.woff2"))
    assert not any(pat.fullmatch(x) for x in ("/../reader/server.py", "/fonts/../app.js", "/index.html", "/fonts/..%2fx.woff2", "/a/app.js"))
    page = (server.APP / "index.html").read_text(encoding="utf-8") + (server.APP / "app.css").read_text(encoding="utf-8")
    assert all((server.APP / x.lstrip("/")).is_file() for x in re.findall(r"/?fonts/[\w-]+\.woff2", page))


def test_measures_are_not_cut_into_sentences():
    from reader import ask
    f = [dict(text="129 ورقة (15 سطرا) 18.7×11.8 سم. ورق اصفر حبر اسود واحمر خط النسخ")]
    r = ask.verify("129 ورقة (15 سطرا) ؛ 18.7×11.8 سم. حبر اسود واحمر [1]", f)
    assert len(r) == 1 and r[0]["cited"] == [1] and r[0]["ok"], r
    r = ask.verify("الورق اصفر والحبر اسود واحمر. الخط هو خط النسخ [1].", f)
    assert [x["cited"] for x in r] == [[1], [1]] and all(x["ok"] is not False for x in r), r
    assert ask.verify("كتبه رجل من اهل بغداد سنة الف.", f)[0]["ok"] is False


def test_questions_stay_in_the_manuscripts():
    from reader import ask
    called = {"a": "التعريفات / تاليف الجرجاني", "b": "كتاب في النحو / مجهول", "c": "شرح التعريفات الكبرى / فلان"}
    assert ask.named("من مؤلف كتاب التعريفات؟", called) == ["a"]
    assert ask.named("ما هو الكتاب؟", called) == []
    r = ask.find("ما هي شروط صحة البيع؟", ask.HANDWRITTEN)
    assert len(r) >= 5 and all(x["kind"] in ask.HANDWRITTEN for x in r)
    m = ask.prompt("ومن نسخه؟", r[:1], dict(q="من مؤلفه؟", a="الجرجاني [1]"), {r[0]["ref"]: "عنوان"})
    assert [x["role"] for x in m] == ["system", "user", "assistant", "user"] and "[1]" not in m[2]["content"] and "عنوان" in m[3]["content"]


def test_parts_of_the_page():
    from reader import layout
    ln = lambda x0, x1, y, dy=0: dict(base=[[x0, y], [x1, y + dy]], poly=[[x0, y - 30], [x1, y + dy - 30], [x1, y + dy + 10], [x0, y + 10]])
    L = [ln(500, 700, 100)] + [ln(300, 900, 160 + 60 * i) for i in range(10)] + [ln(950, 1100, 300), ln(100, 220, 400, 90)]
    q = layout.kinds(L, (1200, 1000))
    assert q == ["heading"] + ["text"] * 10 + ["margin"] * 2, q
    assert layout.kinds([ln(100, 900, 100 + 80 * i, 500) for i in range(8)], (1000, 1400)) == ["text"] * 8       # a whole page aslant


def test_night_waits_for_its_moment(tmp=None):
    from reader import night
    keep = night.state, night.waiting, night.time.localtime
    try:
        at = lambda h: (lambda *a: time.struct_time((2026, 12, 24, h, 0, 0, 3, 358, 0)))
        night.state, night.waiting = (lambda: dict(on=True, learnt=0)), (lambda s=None: 25)
        night.time.localtime = at(3)
        assert night.due(4000) and not night.due(60)
        night.waiting = lambda s=None: 5
        assert not night.due(4000)
        night.waiting, night.state = (lambda s=None: 25), (lambda: dict(on=False))
        assert not night.due(4000)
        night.state = lambda: dict(on=True)
        night.time.localtime = at(14)
        assert not night.due(4000)
    finally:
        night.state, night.waiting, night.time.localtime = keep


def test_wrong_lessons_are_left_out():
    from reader.check import weight
    line = "قال رحمه الله تعالى في كتابه الكبير"
    assert weight(line, .95, line) == 1
    assert weight("فال رحمه الله نعالى في كتابه الكبير", .8, line) == 2
    assert weight("باب في أحكام الصلاة والزكاة والصوم", .95, line) == 0


def test_points_turned_back():
    from reader.mend import back
    from PIL import Image
    im = Image.new("L", (400, 300))
    im.putpixel((50, 80), 255)
    for a in (90, 270):
        t = im.rotate(a, expand=True)
        p = max(((x, y) for x in range(t.width) for y in range(t.height)), key=lambda q: t.getpixel(q))
        x, y = back([p], a, im.size, t.size)[0]
        assert abs(x - 50) < 3 and abs(y - 80) < 3, (a, x, y)


def test_private_link_opens_only_with_its_key():
    from reader import outside
    keep = dict(outside.now)
    try:
        outside.now.update(url="https://a-b.trycloudflare.com", key="K" * 43)
        ok, H, O = "mr=" + "K" * 43, "a-b.trycloudflare.com", "https://a-b.trycloudflare.com"
        ask = outside.admit
        assert ask("/k/" + "K" * 43, H, None, None) == "enter" and ask("/", H, None, ok) == "in" and ask("/api/upload?name=x", H, O, "a=b; " + ok) == "in"
        for bad in (("/", H, None, None), ("/", H, None, "mr=wrong"), ("/k/wrong", H, None, None), ("/k/", H, None, None), ("/", "other.com", None, ok), ("/api/upload", H, "https://evil.example", ok),
                    ("/api/share", H, O, ok), ("http://x/api/share", H, O, ok), ("/api/start", H, O, ok), ("/", H, None, "mr=\u00e9")):
            assert ask(*bad) == "no", bad
        outside.now.update(url=None, key=None)
        assert ask("/", H, None, "mr=") == "no" and ask("/k/", "", None, None) == "no"
    finally:
        outside.now.update(keep)


def test_token_is_locked():
    from reader import outside
    x = outside._dpapi(b"123456:secret", True)
    assert b"secret" not in x and outside._dpapi(x, False) == b"123456:secret"


def test_telegram_bot():
    """A pretend Telegram on this computer: pairing, strangers, a file, a file that is too large."""
    import base64
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from reader import outside as o
    said = []

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            a = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            m = self.path.rsplit("/", 1)[1]
            said.append((m, a))
            self.back(json.dumps(dict(result=dict(file_path="d/x.jpg") if m == "getFile" else dict(message_id=len(said)))).encode())

        def do_GET(self):
            self.back(b"PICTURE")

        def back(self, b):
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = o.API, o.FILE, dict(o._hands), dict(o._run), dict(o.now)
    got, jobs = [], [dict(id="7", state="reading", percent=50, total=1, first=None, error=None)]
    try:
        with tempfile.TemporaryDirectory() as d:
            o.API, o.FILE = f"http://127.0.0.1:{srv.server_port}", Path(d) / "o.json"
            o._hands.update(receive=lambda n, b: got.append((n, b)) or dict(id="7", total=1), show=lambda: jobs, lines=lambda k: ["first words"], name=lambda: "")
            o._run.update(code="abc", watch=[])
            o.now.update(url="https://a.trycloudflare.com", key="KEY")
            o.keep(token=base64.b64encode(o._dpapi(b"1:x", True)).decode(), bot="b")
            msg = lambda i, **k: dict(chat=dict(id=i, type="private"), message_id=1, **{"from": dict(language_code="en")}, **k)
            pic = dict(file_id="f", file_size=9, file_name="page.jpg")
            o.hear(msg(5, text="/start wrong"))
            o.hear(msg(5, document=pic))
            assert not said and not got
            o.hear(msg(1, text="/start abc"))
            assert o.kept()["owner"] == 1 and "/k/KEY" in said[-1][1]["text"]
            n = len(said)
            o.hear(msg(5, text="/start abc"))
            o.hear(msg(5, document=pic))
            assert len(said) == n and not got                               # a stranger hears nothing
            o.hear(msg(1, document=pic))
            assert got == [("page.jpg", b"PICTURE")]
            o.hear(msg(1, document=dict(pic, file_size=30_000_000)))
            assert len(got) == 1 and "20 MB" in said[-1][1]["text"]
            o.report()
            assert "50%" in said[-1][1]["text"]
            jobs[0].update(state="done", first="up_1")
            o.report()
            assert "first words" in said[-1][1]["text"] and said[-1][1]["text"].endswith("#up_1") and not o._run["watch"]
    finally:
        o.API, o.FILE = old[:2]
        for d, k in ((o._hands, old[2]), (o._run, old[3]), (o.now, old[4])):
            d.clear()
            d.update(k)
        srv.shutdown()


def test_page_scripts_share_no_names():
    """All scripts share one space: a name declared twice silently switches a whole file off."""
    import re, shutil, subprocess, tempfile
    if not shutil.which("node"):
        return
    app = Path(__file__).parent.parent / "app"
    files = re.findall(r'src="/(\w+\.js)"', (app / "index.html").read_text("utf-8"))
    with tempfile.TemporaryDirectory() as d:
        (f := Path(d) / "all.js").write_text("\n".join((app / x).read_text("utf-8") for x in files), "utf-8")
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-600:]


def test_every_sentence_has_arabic():
    """Fixed sentences on the screens and in the error messages must be in app/lang.js."""
    import re
    from reader import server
    lang = (server.APP / "lang.js").read_text(encoding="utf-8")
    js = "".join((server.APP / f).read_text(encoding="utf-8") for f in ("app.js", "teach.js", "talk.js", "say.js", "dock.js", "finds.js", "word.js", "letters.js", "glass.js", "phone.js", "aloud.js", "follow.js", "peek.js", "map.js", "make.js"))
    said = set(x for x in re.findall(r"(?:E\('\w+',\{[^{}]*\},|say\(|placeholder:|'aria-label':|title:)'([A-Z][^'\\]*[a-z][^'\\]*)'", js) if x == x.strip())
    py = "".join(Path(server.__file__).with_name(f).read_text(encoding="utf-8") for f in ("server.py", "teach.py", "shelf.py", "translate.py", "intake.py", "compare.py", "memory.py", "letters.py", "outside.py", "voice.py"))
    said |= set(re.findall(r'raise ValueError\("([^"]+)"\)', py)) - {"Unknown job", "Unknown kind of file"}
    gone = [x for x in said if f"'{x}':" not in lang and f'"{x}":' not in lang and "${" not in x]
    assert len(said) > 120 and not gone, gone


def test_languages_are_told_apart():
    from reader.tongue import tell
    for k, x in dict(ar="الحمد لله رب العالمين والصلاة والسلام على سيدنا محمد وعلى آله وصحبه أجمعين وبعد فهذه رسالة في بيان أحكام الصلاة",
                     fa="منت خدای را عز و جل که طاعتش موجب قربتست و بشکر اندرش مزید نعمت هر نفسی که فرو می رود ممد حیاتست و چون بر می آید مفرح ذات",
                     tr="بو کتابی تألیف ایدن کیمسه دیر که حق تعالی حضرتلرینه حمد و ثنادن صکره معلوم اوله که بو رساله ده نیجه فائده لر بیان اولنمشدر").items():
        assert tell(x)[0] == k, (k, tell(x))


def test_translation_passages():
    from reader import translate as t
    L = [dict(n=i, text=f"سطر {i}", conf=.9 if i < 4 else .5) for i in range(9)]
    P = t.passages(L, {0: "نص مطبوع", 1: "ثان", 2: "ثالث"})
    assert [x for p in P for x in p["n"]] == list(range(9)) and [len(p["n"]) for p in P] == [4, 5]
    assert P[0]["printed"] and not P[0]["low"] and P[1]["low"] and P[0]["text"].startswith("نص مطبوع")
    assert t.passages([dict(n=0, text="خطأ", conf=.2, fixed="صواب")], {0: "مطبوع"})[0]["text"] == "صواب", "a correction by hand comes first"
    assert t.useless("بر من بو كتاب", "بر من بو كتاب") and t.useless("x", "") and t.useless("x", "أو لجسد جسمي " * 12)
    assert not t.useless("منت خدای را عز و جل", "الفضل لله عز وجل الذي طاعته تقرب")
    assert t.language("قليل", ["fa"]) == ("fa", False)


def test_finds_on_a_page():
    from reader import finds as f
    w = "وقد قال الله تعالي ان الله يامركم ان تؤدوا الاماناب الي اهلها واذا حكمتم بين الناس ان تحكموا بالعدل فدل علي وجوب ذلك".split()
    v, = f.verses(w)
    assert (v["sura"], v["verse"]) == (4, 58) and w[v["a"]] == "ان" and w[v["b"]] == "بالعدل", v
    assert not f.verses("بسم الله الرحمن الرحيم وبه نستعين علي ما نريد من شرح هذا الكتاب المبارك".split()), "the opening formula is not a quotation"
    d = lambda s: [x["year"] for x in f.dates(s.split())]
    assert d("في شهر رجب سنة سبع وتسعين وتسعمائة") == [997] and d("سنة خمس مائة وعشرين") == [520] and d("سنه ١٠٣٣") == [1033] and not d("سنة سبع وتسعين")
    assert f.western(1) == "622-623" and f.western(1448) == "2026-2027"
    assert [n["kind"] for n in f.formulas("تم الكتاب بعون الله علي يد الفقير محمد".split())] == ["end", "copyist"]


def test_two_copies():
    from reader import compare as c
    page = lambda s, sure=.95: dict(lines=[dict(n=0, text=s, chars=[[x, .5, .5, sure] for x in s])])
    a = "الحمد لله رب العالمين والصلاة على محمد وآله أجمعين وبعد فهذه رسالة نافعة في الفقه"
    r = c.run(page(a), page(a.replace("نافعة", "لطيفة").replace("العالمين", "العالمبن").replace("أجمعين ", "")))
    got = {o["v"]: " ".join(w["t"] for w in o["x"]) for o in r["rows"] if o["v"] != "same"}
    assert got == {"real": "نافعة", "look": "العالمين", "one": "أجمعين"}, got
    try:
        c.run(page(a), page("كلام آخر لا يشبه ذلك"))
        assert False
    except ValueError:
        pass


def test_edits_are_remembered():
    """Splits, joins and misread words are found again, in the right place; a refusal and a take-back are respected."""
    import tempfile
    from reader import library, memory as m
    assert m.pairs("في بيتالله الحرام".split(), "في بيت الله الحرام".split()) == [(0, 1, 0, 1), (1, 2, 1, 3), (2, 3, 3, 4)]
    assert m.pairs("قال ا لشيخ".split(), "قال الشيخ".split()) == [(0, 1, 0, 1), (1, 3, 1, 2)]
    chars = lambda s, p=.5: [[c, 1 - (i + 1) / len(s), 1 - i / len(s), p] for i, c in enumerate(s)]
    W = m.placed(chars("في بيتالله الحرام"), "في بيتالله الحرام", "في بيت الله الحرام")
    assert [w[0] for w in W] == ["في", "بيت", "الله", "الحرام"] and [w[6] for w in W] == [False, True, True, False]
    assert W[0][1] > W[1][1] > W[2][1] > W[3][1] >= 0                 # right to left along the line
    keep, d = (m.EDITS, m.NO, library.CJ, library.corrections, dict(m._c)), Path(tempfile.mkdtemp())
    fixed = {("p1", 0): "في بيت الله الحرام", ("p1", 1): "كتاب الطهارة"}
    try:
        m._c.clear()
        m.EDITS, m.NO, library.CJ, library.corrections = d / "e", d / "n", d / "c", lambda key=None, whole=False: fixed
        m.note("p1", 0, "في بيتالله الحرام", "", fixed["p1", 0])
        m.note("p1", 1, "كتاب الطهاوة", "", fixed["p1", 1])
        see = lambda s, page="p1", n=7: [(o["was"], o["now"], o["kind"]) for o in m.suggest(page, n, m.placed(chars(s), s))]
        assert see("طاف في بيتالله سبعا") == [("بيتالله", "بيت الله", "split")]
        assert see("باب الطهاوة من الحدث") == [("الطهاوة", "الطهارة", "word")]
        assert not see("هذا كلام صحيح لا شيء فيه")
        assert not see("في بيتالله الحرام", n=0)                    # not where it was corrected already
        m.refuse("بيتالله", "بيت الله", "p1", 7)
        assert not see("طاف في بيتالله سبعا") and see("طاف في بيتالله سبعا", n=8)
        m.refuse("بيتالله", "بيت الله")
        assert not see("طاف في بيتالله سبعا", n=8)
        del fixed["p1", 1]                                           # taken back: forgotten
        m.note("p1", 1, "كتاب الطهاوة", "", "")
        assert not see("باب الطهاوة من الحدث")
    finally:
        m.EDITS, m.NO, library.CJ, library.corrections = keep[:4]
        m._c.clear()


def test_half_corrected_lines_do_not_teach():
    import tempfile
    from reader import library, train
    keep, d = (library.PACK, library.CJ, library.CB, train.PACK, library.backup), Path(tempfile.mkdtemp())
    try:
        library.PACK = train.PACK = d
        library.CJ, library.CB, library.backup = d / "corrections.jsonl", d / "corrections.bin", lambda: None
        library.correct("p", 0, "سطر كامل صحيح", "train", b"x", 900)
        library.correct("p", 1, "سطر فيه كلمة", "train", b"x", 900, True)
        assert len(library.corrections()) == 2 and list(library.corrections(whole=True)) == [("p", 0)]
        assert [r["line"] for r in train.load("corrections", "train")] == [0]
        library.correct("p", 0, "سطر نصفه", "train", b"x", 900, True)
        assert not library.corrections(whole=True) and not train.load("corrections", "train")
    finally:
        library.PACK, library.CJ, library.CB, train.PACK, library.backup = keep


def test_letters_keep_their_place():
    from reader import letters, teach
    s = "بسم الله"
    ch = [[c, 1 - (i + 1) / len(s), 1 - i / len(s), .9] for i, c in enumerate(s)]
    L, W = letters.cuts(ch), teach.spans(ch)
    assert len(L) == 7 and all(W[c["w"]][0][c["k"]] == c["c"] for c in L)
    assert [c["form"] for c in L] == ["start", "middle", "end", "alone", "start", "middle", "end"]


def test_file_queue():
    from tests.test_intake import main
    main()


def test_catalogue_questions_need_no_model():
    from reader import ask, library, server
    called = {k: v["title"] for k, v in server.CAT.items()}
    k = next(k for k, v in server.CAT.items() if not k.startswith("up_") and v["author"] and 14 < len(v["title"].split("/")[0]) < 50 and "[" not in v["title"])
    t, rec = called[k].split("/")[0].strip(), lambda x: dict(library.details(server.CAT[x]["id"]), call=[server.CAT[x]["call"]])
    found, parts = ask.quick(f"من مؤلف كتاب «{t}»؟", called, rec)
    assert k in [r["ref"] for r in found] and all(p["ok"] and p["cited"] for p in parts)
    who = library.details(server.CAT[k]["id"])
    assert dict(who)["Author"][0].strip(" .،")[:12] in " ".join(p["text"] for p in parts)
    assert ask.quick("ما حكم الهبة؟", called, rec) is None and ask.quick(f"ما رأي المؤلف في {t}؟", called, rec) is None


def test_training_steps_aside():
    import tempfile
    import time
    from pathlib import Path
    import torch
    from reader import quiet
    old = quiet.WISH, quiet.FREE, dict(quiet._c)
    d = Path(tempfile.mkdtemp())
    try:
        quiet.WISH, quiet.FREE = d / "q.json", d / "q.free"
        quiet._c["put"] = 0.
        n = torch.nn.Linear(4, 4)
        o = torch.optim.AdamW(n.parameters())
        assert quiet.aside(n, o) == 0
        quiet.please(1.5)
        t = time.time()
        assert 1 < quiet.aside(n, o, ({"a": torch.ones(2)},)) < 5 and time.time() - t > 1 and not quiet.free()
    finally:
        quiet.WISH, quiet.FREE = old[:2]
        quiet._c.update(old[2])


def test_added_files_on_the_front_page():
    from reader import server
    r = server.search()
    assert not any(b["key"].startswith("up_") for b in r["books"])
    done = [f["read"] >= f["pages"] for f in r["recent"]]
    assert done == sorted(done, reverse=True) and all(f["key"] in server.CAT and 0 < f["read"] <= f["pages"] for f in r["recent"])
    assert server.search("كتاب")["recent"] == []


def test_the_earlier_way_stays():
    import tempfile
    from pathlib import Path
    from reader import server
    old = server.WAY
    try:
        server.WAY = Path(tempfile.mkdtemp()) / "way.json"
        assert server.fast()
        server.set_way("earlier")
        assert not server.fast()
        server.set_way("careful")
        assert server.fast() and server.way() == "careful"
        server.set_way("fast")
        assert server.fast()
        try:
            server.set_way("other")
            raise RuntimeError("accepted")
        except ValueError:
            pass
    finally:
        server.WAY = old


def test_careful_reading():
    from reader import careful, index
    from reader.core import open_reader
    from reader.harvest import page_crops
    key = index.connect().execute("select page from page where conf>.8 and page not like 'up~_%' escape '~' order by page limit 1").fetchone()[0]
    ims, rec = page_crops(key)[2][:6], open_reader()
    out = careful.read(rec, ims)
    assert len(out) == len(ims)
    for (t, p, ch), im in zip(out, ims):
        X = index.pack_chars(rec, ch, im)
        assert 0 <= p <= 1 and all(0 <= a <= b <= 1 for _, a, b, _ in X) and "".join(c[0] for c in X).strip() == t
    again, was = careful.page(rec, key, ims)
    assert len(again) == len(ims) and isinstance(was, bool)


def test_folder_moves():
    """The whole folder works from any drive: old addresses are found in it, and nothing private travels with it"""
    import os
    import subprocess
    code = "from reader import here, PICS, ROOT; print(PICS == ROOT / 'pics', here(chr(68) + ':/pics/a/b.jpg') == str(ROOT / 'pics/a/b.jpg'))"
    out = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, env=dict(os.environ, READER_OWN_FOLDER="1"), capture_output=True, text=True)
    assert out.stdout.split() == ["True", "True"], out.stdout + out.stderr[-500:]
    from tools import pack
    to = {str(b).replace("\\", "/") for _, b in pack.plan()}
    assert {"Moon.bat", "reader/server.py", "app/opening.js", "app/moonlogo.png", "app/moonwhite.png", "python/pythonw.exe", "ollama/ollama.exe", "data/places.json"} <= to
    assert not any(x.endswith(("outside.json", "tunnel.yml")) or x.startswith(("data/public/", "backups/", "tmp/", "runs/")) for x in to)


def test_program_loads():
    """Every part can be loaded: a mistake in one once kept the app from starting after a restart"""
    import ast
    import importlib
    for d in ("reader", "tools"):
        for p in (ROOT / d).glob("*.py"):
            ast.parse(p.read_text(encoding="utf-8"), str(p))
    for m in ("server", "outside", "shelf", "ask", "translate", "catalog"):
        importlib.import_module("reader." + m)
    from reader import outside
    outside.program()
    assert "/opening.js" in (ROOT / "app/index.html").read_text(encoding="utf-8")


def test_old_dictionaries():
    from reader import lexicon as L
    assert dict(L.bare("والكتاب"))["كتاب"] == 1 and "نسخ" in dict(L.pattern("منسوخ")) and L._holds("قال", "قول")
    if L.DB.exists():
        F = lambda r: r.replace("ي", "و").replace("ا", "و")
        hit = [F(L.roots(w)[0][0]) == F(r) for w, r in (p.split() for p in L.KNOWN.split("|")) if L.roots(w)]
        assert sum(hit) >= 54, sum(hit)
        m = L.look("المنطق")
        assert m["roots"][0]["root"] == "نطق" and m["terms"]
        assert not L.look("xyz")["roots"]


def test_hadith_is_found_in_misread_words():
    from reader import finds, hadith
    if not hadith.ready():
        return
    s = "قال سألت الضامة عن رجل ثم إني تارك فيكم الثقلين كتاب الله وعترني أهل بيني فإنهما لن يفترقا حتى يردا علي الحوض وهذا كلام آخر"
    f = hadith.look(s.split())
    assert f and f[0]["err"] < .2 and "عترتي" in f[0]["text"].replace("وعترتي", "عترتي"), f
    assert not hadith.look("الحمد لله رب العالمين والصلاة والسلام على خير خلقه محمد وآله الطاهرين أجمعين وسلم تسليما كثيرا".split())
    q = finds.look([dict(n=1, text="قل هو الله أحد الله الصمد لم يلد ولم يولد ولم يكن له كفوا أحد")])
    assert q["verses"] and not q["sayings"]                          # a verse is a verse, though hadith books quote it


def test_discover():
    from reader import discover as d
    assert d.hijri("1169 هـ. = [1755]") == (1169, 1169) and d.hijri("[بين 1100-1199 هـ. = 1688-1785]") == (1100, 1199) and d.hijri("[تاريخ الانتاج غير محدد]") is None
    assert d.year(1169) == (1755, 1756) and 1169 in d.year(1755, False) and d.year(1) == (622, 623)
    assert d.abjad("بِسْمِ اللهِ الرَّحْمٰنِ الرَّحِيمِ")["total"] == 786 and d.abjad("خراب")["total"] == 803
    M = d.load()["M"]
    cat = {r: dict(author="") for r in M}
    o = d.overview(cat)
    assert sum(t[1] for t in o["time"]) + o["wide"] == o["dated"] <= o["all"] == len(M)
    y, n, _ = max(o["time"], key=lambda t: t[1])
    assert len(d.between(y, y + 24, cat)) == n                       # a bar shows as many as it counts
    p = d.people(role="copyist", limit=1)["people"][0]
    assert len(d.person(p["id"], cat)["roles"]["copyist"]) == p["n"]["copyist"]
    w = d.works(limit=1)["works"][0]
    assert sum(len(g["ids"]) for L in d.work(w["id"], cat)["links"].values() for g in L) == w["n"]


def test_two_readers_side_by_side():
    from reader import two
    a, b = two.words("الحمد لله المحسود بنعمته", "الحمد لله المحمود بنعمته")
    assert [w for w, d in a if d] == ["المحسود"] and [w for w, d in b if d] == ["المحمود"]
    a, b = two.words("علي بن ابراهيم", "على بن إبراهيم عن")             # spelling alone is no difference
    assert [d for _, d in a] == [False] * 3 and b[3] == ["عن", True]
    assert two.words("", "كتاب") == ([], [["كتاب", True]])


def test_rented_machine():
    """tools/cloud.py and cloud/start.sh: the key alone opens the door, nothing private travels, no Windows part is asked for"""
    import sys
    from reader import outside
    sys.path.insert(0, str(ROOT / "tools"))
    import cloud
    keep = dict(outside.now), outside.CLOUD
    try:
        outside.CLOUD = "https://abc-8791.proxy.runpod.net"
        outside.now.update(url=outside.CLOUD, key="K" * 43)
        ok, ask = "mr=" + "K" * 43, outside.admit
        assert ask("/k/" + "K" * 43, "anything", None, None) == "enter" and ask("/", "anything", outside.CLOUD, ok) == "in"
        for bad in (("/", "x", None, None), ("/k/no", "x", None, None), ("/", "x", "https://evil.example", ok), ("/api/start", "x", outside.CLOUD, ok), ("/api/share", "x", None, ok)):
            assert ask(*bad) == "no", bad
    finally:
        outside.now.update(keep[0])
        outside.CLOUD = keep[1]
    to = [str(b).replace("\\", "/") for _, b in cloud.plan()]
    assert not any(x.endswith(("outside.json", "tunnel.yml", "cloud.key", ".exe", ".whl", ".pdf")) or x.startswith(("backups/", "tmp/", "runs/", "python/", "models/ollama")) for x in to)
    for need in ("reader/server.py", "data/readings.db", "data/two.json", "models/mine/best.pt", "models/mine/big.pt", "models/phoenix/model.mlmodel", "pics/all_manuscripts.jsonl", "app/index.html"):
        assert need in to, need
    for f in (ROOT / "reader").glob("*.py"):
        assert f.name == "__init__.py" or "CREATE_NO_WINDOW" not in f.read_text(encoding="utf-8"), f.name


def test_line_pictures_made_again():
    """Without the .bin file a page gets its line pictures back from the photo"""
    import shutil
    from reader import harvest as h
    old, new = h.PAGES, Path(tempfile.mkdtemp())
    k = sorted(f.stem for f in old.glob("*.bin"))[3]
    want = h.page_crops(k)[2]
    shutil.copy(old / f"{k}.json", new)
    try:
        h.PAGES = new
        got = h.page_crops(k)[2]
        assert [i.size for i in got] == [i.size for i in want] and (new / f"{k}.bin").exists()
        assert max(np.abs(np.asarray(a, int) - np.asarray(b, int)).mean() for a, b in zip(got, want)) < 8
    finally:
        h.PAGES = old



def test_linked_catalogue():
    """Records as BIBFRAME: the four ways of writing say the same, and what a program found is kept apart"""
    import xml.etree.ElementTree as X
    from reader import bibframe as b
    r = dict(folder_name="X1", source_url="https://example.org/1", call_number="MS1", bib_id="1", fields=[
        dict(tag="008", control=True, value="                                   ara d"), dict(tag="245", subfields=[["a", "كتاب \"الماء\" /"], ["c", "تأليف <زيد> & عمرو."]]),
        dict(tag="100", subfields=[["a", "زيد،"], ["d", "توفي 300،"], ["e", "مؤلف."]]), dict(tag="700", subfields=[["a", "عمرو،"], ["e", "ناسخ."]]), dict(tag="336", subfields=[["b", "txt"]])])
    G = [b.record(r, [dict(kind="verse", what="2:255", name="البقرة 255", page="X1"), dict(kind="person", what="z", name="بكر", page="X1")])]
    n = len(G[0].t)
    assert n == len(b.nt(G).splitlines()) == sum(len(d) for d in X.fromstring(b.rdf(G)))
    assert n == sum(len(v) for d in json.loads(b.jsonld(G))["@graph"] for k, v in d.items() if k != "@id")
    T = b.nt(G)
    assert "relators/aut" in T and "relators/scr" in T and "languages/ara" in T and 'كتاب \\"الماء\\"' in T
    notes = [s for s, p, o in G[0].t if p.endswith("#hasTarget")]
    assert len(notes) == 2 and not any(s in notes for s, p, o in G[0].t if "bibframe" in p)
    copy = next(o for s, p, o in G[0].t if s.endswith("#Instance") and p.endswith("/contribution"))
    assert any(s == copy and o.endswith("relators/scr") for s, p, o in G[0].t)        # the copyist belongs to the copy, not to the work


def test_what_the_library_of_congress_reads():
    """The fields that its own converter (marc2bibframe2) turns into statements, and copies kept elsewhere"""
    from reader import bibframe as b
    f = lambda tag, *S: dict(tag=tag, control=False, subfields=[list(x) for x in S])
    T = b.ttl([b.record(dict(folder_name="x", fields=[f("245", ("a", "كتاب /"), ("n", "الجزء الاول")), f("340", ("a", "ورق"), ("c", "خط النسخ"), ("d", "حبر"), ("g", "اسود")), f("082", ("a", "615.5")),
        f("535", ("a", "مكتبة مجلس الشورى : 5،"), ("c", "طهران، ايران")), f("561", ("a", "عليها تملك")), f("583", ("a", "ترميم"), ("k", "اسم العامل"))]))])
    for x in ("bf:partNumber", "bf:Script", "bf:AppliedMaterial", "bf:ColorContent", "bf:ClassificationDdc", "نسخة أخرى: مكتبة مجلس الشورى : 5، طهران", "bf:custodialHistory", "ترميم"):
        assert x in T, x
    assert "اسم العامل" not in T                                     # who did the repair stays out


def test_real_links():
    """A person is tied to the outside only when name, father and year agree; one person has one address in every record"""
    from reader import authority as a, bibframe as b
    assert a.years("602-676 هجري.") == [(1205, 1206), (1277, 1278)] and a.years("توفي 329 هجري")[0] is None and a.years("")[1] is None
    hilli = dict(names=["المحقق الحلي", "جعفر بن الحسن بن يحيى الحلي"], born=[(1205, 9)], died=[(1277, 11)], lc=["n1"], viaf=["2"])
    x = dict(name="المحقق الحلي، جعفر بن الحسن بن يحيى", dates="602-676 هجري.", n=1)
    assert a.match(dict(k=x), dict(Q1=hilli)) == dict(k="Q1")
    for wrong in (dict(x, dates="502-576 هجري"), dict(x, dates=""), dict(x, name="المحقق الحلي، الحسن بن جعفر بن يحيى", dates="توفي 676 هجري")):
        assert not a.match(dict(k=wrong), dict(Q1=hilli)), wrong
    assert not a.match(dict(k=x), dict(Q1=hilli, Q2=hilli))                                 # two who fit as well: nobody
    assert a.person("الطوسي، محمد بن الحسن", "385-460 هجري")[0] == a.person("الطوسى، محمد بن الحسن", "385-460 هجري.")[0] != a.person("الطوسي، محمد بن الحسن", "")[0]
    r = dict(folder_name="X1", source_url="https://example.org/1", fields=[dict(tag="245", subfields=[["a", "كتاب"]]), dict(tag="041", subfields=[["a", "ara"], ["a", "per"], ["h", "tur"]]),
             dict(tag="650", subfields=[["a", "اللغة العربية"], ["x", "نحو"], ["v", "مخطوطات."]]), dict(tag="630", subfields=[["a", "القرآن"], ["v", "مخطوطات"]]), dict(tag="650", subfields=[["a", "المنطق"], ["x", "شعر"]])])
    T = b.nt([b.record(r)])
    assert "languages/per" in T and "languages/tur" not in T and "names/n79046204" in T
    assert "hasExactExternalAuthority> <http://id.loc.gov/authorities/subjects/" in T and "hasBroaderExternalAuthority> <http://id.loc.gov/authorities/subjects/" in T


def test_summary_form():
    """What the model wrote is kept only where it names a line of the page, and nothing is said twice"""
    from reader import wise
    d = dict(topic="الماء", summary="تتحدث الصفحة عن طهارة الماء وأحكامه.", points=[dict(text="الماء كله طاهر حتى يعلم أنه قذر", line=3), dict(text="الماء كله طاهر حتى يعلم قذره", line=4), dict(text="حد الكر ستمائة رطل عندهم", line=99)])
    a = wise.told(json.dumps(d), {3, 4})
    assert [p["lines"] for p in a["points"]] == [[3]] and not a["unclear"]
    assert wise.told('{"topic": "cut', {1})["unclear"]


def test_tafsir_and_links():
    from reader import links, tafsir
    if tafsir.DB.exists():
        x = tafsir.look(24, 35)
        assert x and all(len(t["text"].split()) <= 110 and t["a"] <= 35 <= t["b"] for t in x)   # an excerpt, never the book
        assert tafsir.look(200, 1) == []
    if links.ready():
        L = links.near("126596_MS60")
        assert L and all(m != "126596_MS60" and .45 <= s <= 1.01 for m, s in L) and links.near("nothing") == []


def test_moon_door():
    """The door for mooon.site opens to Moon alone, and to its own addresses alone"""
    from reader import moon
    assert moon.may("https://mooon.site", "/moon/hello") and moon.may("https://www.mooon.site", "/moon/page")
    for origin, path in (("https://mooon.site", "/api/jobs"), ("https://mooon.site", "/"), ("https://mooon.site.evil.com", "/moon/hello"), ("http://mooon.site", "/moon/hello"), ("https://evil.com", "/moon/hello"), ("null", "/moon/hello"), ("", "/api/jobs")):
        assert not moon.may(origin, path), (origin, path)


def test_guide_finds_the_lines():
    """The cursor gives the model the lines a question is about, and asks for names only when they are wanted"""
    import re
    from reader import guide
    L = [(i, f"كلام عام في السطر {i}") for i in range(1, 90)]
    L[69] = (70, "كل ماء طاهر حتى يعلم أنه قذر")
    got = guide.around(L, "متى يكون الماء طاهرا؟")
    assert any(n == 70 for n, _ in got) and len(got) < len(L)
    assert [n for n, _ in got] == sorted(n for n, _ in got)
    assert re.search(guide.LIST, "ما الآيات المذكورة هنا؟") and not re.search(guide.LIST, "كم حجم الكر؟")


def test_visual_shortcut():
    """Turning Arabic round letter by letter is the same as the slow way; anything else still takes the slow way"""
    from kraken.lib.functional_im_transforms import text_reorder
    from reader.text import visual
    for x in ("بسم الله الرحمن الرحيم", "", "لا إله إلا الله", "سنة 1235 هـ", "(باب) في الماء", "abc كتاب", "قال: نعم", "گفت پیغمبر چه"):
        assert visual(x) == text_reorder(x, base_dir="R"), x


def test_letters_keep_their_places():
    """When a word is mended, the other letters stay where they were and the new ones share the room"""
    from reader.text import visual
    from reader.together import fit
    old, new = "قال ثلاثن رجلا", "قال ثلاثين رجلا"
    ch = [[c, i * 10, i * 10 + 9, .9] for i, c in enumerate(visual(old))]
    assert fit(ch, old, old) is ch
    got = fit(ch, old, new)
    assert "".join(c[0] for c in got) == visual(new)
    assert got[0] == ch[0] and got[-1] == ch[-1]
    assert all(a[1] <= b[1] and a[1] <= a[2] for a, b in zip(got, got[1:]))
    assert [c for c in fit([], "", "")] == []


def test_mending_needs_the_ink():
    """A word that is in no book gives way to one the ink bears; a sound word and a word far from the ink stay"""
    from reader import lore, together
    if not lore.ready():
        return
    import torch
    from reader.text import visual

    class Codec:
        c2l = {c: [i + 1] for i, c in enumerate(" ابتثجحخدذرزسشصضطظعغفقكلمنهويةىأإآؤئء")}
    size = len(Codec.c2l) + 1

    def ink(text, also=()):                                          # frames that show this text; also: (place, letter, how strongly)
        v = visual(text)
        p = torch.full((3 * len(v) + 1, size), 1e-6)
        p[:, 0] = 1.
        for i, c in enumerate(v):
            p[3 * i + 1, 0], p[3 * i + 1, Codec.c2l[c][0]] = 1e-4, .9
        for place, c, how in also:
            p[3 * place + 1, Codec.c2l[c][0]] = how
        return (p / p.sum(1, keepdim=True)).log()
    said = "قال رسول الله صلى الله علبه وسلم"
    at = visual(said).index("ب")
    got, did = together.mend(said, [ink(said, [(at, "ي", .3)])], Codec)
    assert did == [("علبه", "عليه")] and got == "قال رسول الله صلى الله عليه وسلم", (got, did)
    assert together.mend(said, [ink(said)], Codec)[1] == []          # the ink shows nothing but the letter as it was read
    fine = "الحمد لله رب العالمين"
    assert together.mend(fine, [ink(fine)], Codec) == (fine, [])


def test_earlier_text_is_kept():
    """Reading again keeps the text as it was, and says which words were mended"""
    import tempfile
    from pathlib import Path
    from PIL import Image
    from reader import again, index, together

    class R:
        name = "x"
        steps = staticmethod(lambda im: 10)
    was = index.DB, again.BEFORE
    d = tempfile.mkdtemp()
    try:
        index.DB, again.BEFORE = Path(d) / "r.db", Path(d) / "b.db"
        c, b, im = index.connect(), again.before(), [Image.new("L", (90, 30))]
        index.save(c, R, "p", im, [("ثلاثن", .5, [["ا", 0, 1, .5]])])
        again.keep(c, b, "p")
        new = together.Reading([("ثلاثين", .6, [["ا", 0, 1, .5]])])
        new.changes = [[("ثلاثن", "ثلاثين")]]
        index.save(c, R, "p", im, new, True)
        again.keep(c, b, "p")                                        # a second time does not cover the first record
        assert again.earlier("p") == {0: ("ثلاثن", .5)} and again.earlier("q") == {}
        assert c.execute("select n,was,now from mended").fetchall() == [(0, "ثلاثن", "ثلاثين")]
        assert c.execute("select model from page").fetchone()[0].endswith("++") and again.todo(c, "x") == []
        c.close(), b.close()
    finally:
        index.DB, again.BEFORE = was


def test_lines_grow_to_their_ink():
    """A line cut short grows as far as its writing goes, stops at its neighbour, and only counts when the reader agrees"""
    import numpy as np
    from PIL import Image, ImageDraw
    from reader import wider
    im = Image.new("L", (900, 300), 225)
    g = ImageDraw.Draw(im)
    for x in range(100, 800, 14):                                    # strokes from 100 to 800
        g.line([(x, 120), (x + 5, 150)], fill=30, width=5)
    box = lambda a, b: dict(poly=[[a, 110], [b, 110], [b, 160], [a, 160]], base=[[a, 150], [b, 150]])
    got = wider.page(im, [box(200, 740)])[0]
    X = [p[0] for p in got["poly"]]
    assert min(X) < 115 and 785 < max(X) < 840, (min(X), max(X))
    assert [p[0] for p in got["base"]] == sorted(p[0] for p in got["base"])
    assert wider.page(im, [box(80, 830)]) == {}                      # already whole
    two = wider.page(im, [box(100, 400), box(430, 810)])
    assert all(max(p[0] for p in two[n]["poly"]) <= 430 for n in two if n == 0)
    ch = lambda t, p: [[c, i, i, p] for i, c in enumerate(t[::-1])]
    old = ("كتاب الطهارة", .9, ch("كتاب الطهارة", .9))
    more = "هذا كتاب الطهارة"
    assert wider.better(old, (more, .9, ch(more, .9))) and not wider.better(old, (more, .5, ch(more, .5)))
    assert not wider.better(old, old) and not wider.better(old, ("شيء آخر بعيد عنه تماما", .9, ch("شيء آخر بعيد عنه تماما", .9)))


def test_hard_letters_get_more_turns():
    from reader import confused
    n, bad, mix = confused.count([("بيت", "تيت"), ("باب", "باب")])
    assert n["ب"] == 3 and bad["ب"] == 1 and mix[("ب", "ت")] == 1
    r = {"ا": .02, "ل": .02, "غ": .2, "ز": .15}
    assert confused.weight("غزغز", r) > confused.weight("الغز", r) > confused.weight("الال", r) >= .5
    assert confused.weight("غز", {}) == 1


def test_rereading_steps_aside():
    """The re-reading never works at the same time as another program on the graphics card"""
    from reader import again
    busy, naps = iter([90, 60, 10]), []
    assert again.others(lambda: next(busy), naps.append) == 2 and len(naps) == 2
    assert again.others(lambda: 0, naps.append) == 0 and len(naps) == 2


if __name__ == "__main__":
    random.seed(0)
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok  ", n)

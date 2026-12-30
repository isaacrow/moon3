"""Questions answered from the library, with the pages they come from.

python -m reader.ask "ما حكم الهبة؟"
python -m reader.ask --test        measure finding, answering and refusing on this library's own passages

1. Find passages by word stems and word pieces (so misread letters do not hide a word).
2. A language model on this computer (Ollama) writes an answer from those passages only.
3. Every sentence is compared with the passage it cites; what the passage does not support is marked.
"""
from . import QUIET, ROOT
import argparse
import json
import os
import re
import sqlite3
import subprocess
import time

import requests

from .shelf import DB, FIND, KINDS, STOP, stem, terms, title, words

OLLAMA = "http://127.0.0.1:11434"
KEEP = os.environ.get("READER_CHAT_KEEP", "100s")                     # how long the chat model stays on the card: short here, where the card is shared with the page reader
MODEL = "qwen2.5:7b"
CONTEXT = 6144
NOT_FOUND = dict(ar="لم أجد جواباً عن هذا السؤال في المكتبة.", en="I did not find an answer to this in the library.")
NOT_WRITTEN = dict(ar="لم أجد جواباً عن هذا السؤال في المخطوطات.", en="I did not find an answer to this in the manuscripts.")
HANDWRITTEN = ("manuscript", "catalogue")
RULES = dict(
    ar="""أنت باحث يجيب من مقاطع مرقمة فقط.
- استعمل ما في المقاطع وحدها، ولا تضف شيئاً من عندك.
- ضع بعد كل جملة رقم المقطع الذي أخذتها منه، هكذا [2].
- المقاطع قُرئت آلياً وقد تكون فيها حروف خاطئة؛ لا تبنِ جواباً على كلمة غير واضحة.
- إذا لم يكن الجواب في المقاطع فاكتب فقط: لا يوجد
- أجب بالعربية جواباً وافياً: ابدأ بالجواب المباشر في جملة، ثم اشرح ما يقوله كل مقطع نافع: الأسماء والتواريخ والعناوين والعبارات نفسها، وما تتفق فيه المقاطع وما تختلف.
- اكتب من خمس جمل إلى اثنتي عشرة إن وُجد في المقاطع ما يكفي، في فقرات قصيرة. لا تكرر، ولا تختم بكلام عام.
- المؤلف غير الناسخ: لا تقل إن المؤلف نسخ الكتاب. اكتب بالعربية وحدها.""",
    en="""You are a researcher who answers only from numbered passages.
- Use only what the passages say. Add nothing of your own.
- After every sentence put the number of the passage it comes from, like [2].
- The passages were read by machine and may contain wrong letters; do not build an answer on an unclear word.
- If the answer is not in the passages, write only: NONE
- Answer in English, in full: first the direct answer in one sentence, then what each useful passage says: names, dates, titles, the wording itself, and where the passages agree or differ.
- Write five to twelve sentences if the passages hold enough, in short paragraphs. Do not repeat, and do not end with general remarks.
- The author is not the copyist: do not say the author copied the book.""")


_t = {}


def language(q):
    return "ar" if len(re.findall(r"[\u0600-\u06ff]", q)) >= len(re.findall(r"[A-Za-z]", q)) else "en"


def spans(kinds):
    """Passages of one kind lie together, so the search can stay inside them instead of drowning in the printed books."""
    m = FIND.stat().st_mtime
    if _t.get("spans_at") != m:
        c = sqlite3.connect(FIND, timeout=30)
        _t.update(spans_at=m, spans={k: (a, b) for k, a, b in c.execute("select kind,min(id),max(id) from passage group by kind")})
    return [_t["spans"][k] for k in kinds if k in _t["spans"]]


def named(q, called, most=4):
    """Manuscripts whose title stands in the question, the longest titles first."""
    from .text import skeleton
    have = {skeleton(w) for w in re.findall(r"[\u0600-\u06ff]+", q)}
    plain = {skeleton(w) for w in ("كتاب", "رسالة", "شرح", "في", "من", "على", "مخطوط", "مؤلف", "حاشية", "مجموعة", "ال", "ما", "هو")}
    out = []
    for k, t in called.items():
        w = [skeleton(x) for x in re.findall(r"[\u0600-\u06ff]+", t.split("/")[0])]
        own = [x for x in w if x not in plain]
        if own and sum(map(len, own)) >= 5 and set(own) <= have:
            out.append((len(own), sum(x in have for x in w) / len(w), k))
    return [k for *_, k in sorted(out, reverse=True)[:most]]


def sense(t):
    """Share of the words that are words: some old PDFs hold nothing but signs."""
    W = t.split()
    return sum(len(re.findall(r"[\u0621-\u064a\u066e-\u06d3A-Za-z]", w)) > 1 for w in W) / max(1, len(W))


def heard(q, most=30):
    """Manuscript pages where neighbouring words of the question stand, also misread. -> {(page, line): weight}"""
    from .library import find as near
    from .text import skeleton
    W = [w for w in words(q) if w not in STOP and len(skeleton(w)) > 2][:7]
    s, by, line = {}, {}, {}
    for m, worth in ((3, 1.), (2, .6)):
        for i in range(len(W) - m + 1):
            hits, n = near(" ".join(W[i:i + m]), 40)
            for place, (p, ln, *_) in enumerate(hits):
                s[p] = s.get(p, 0) + worth / (10 + place) / (1 + n / 400)          # what stands everywhere says little
                by[p] = by.get(p, 0) + (2 if m == 3 else 1)
                line.setdefault(p, ln)
    top = sorted((p for p in s if by[p] > 1), key=s.get, reverse=True)[:most]
    return {(p, line[p]): 1 / (5 + n) for n, p in enumerate(top)}


def find(q, kinds=(), limit=8, per=3, raw=False, called=None):
    """Best passages for a question: [dict(id, kind, ref, p, a, b, q, text, score)]"""
    t = list(dict.fromkeys(terms(q)))
    if not t or not FIND.exists():
        return []
    s, g = [x for x in t if x[0] == "s"], [x for x in t if x[0] == "g"]
    c = sqlite3.connect(FIND, timeout=30)
    rank = {}
    only = [f"rowid between {a} and {b}" for a, b in spans(kinds)] if kinds else []
    if kinds and not only:
        return []
    inside = f" and ({' or '.join(only)})" if only else ""
    for part, weight in ((s, 1.), (g, .6)):                          # two rankings, joined by position
        if part:
            rows = c.execute(f"select rowid from word where word match ?{inside} order by rank limit 200", (" OR ".join(f'"{x}"' for x in part[:60]),)).fetchall()
            for n, (i,) in enumerate(rows):
                rank[i] = rank.get(i, 0) + weight / (30 + n)
    if called and "catalogue" in kinds and (N := named(q, called)):       # its own catalogue record comes first
        (a, b), = spans(["catalogue"])
        for i, ref in c.execute(f"select id,ref from passage where id between {a} and {b} and ref in ({','.join('?' * len(N))})", N).fetchall():
            rank[i] = rank.get(i, 0) + 1 - N.index(ref) / 10
    near = {}
    if not raw and kinds and "manuscript" in kinds and (H := heard(q)):
        (a, b), = spans(["manuscript"]) or [(0, -1)]
        for i, ref, x, y in c.execute(f"select id,ref,a,b from passage where id between {a} and {b} and ref in ({','.join('?' * len(H))})", [p for p, _ in H]).fetchall():
            for (p, ln), v in H.items():
                if p == ref and x <= ln < y:
                    near[i] = v
                    rank.setdefault(i, 0)
    if not rank:
        return []
    ids = list(dict.fromkeys([*near, *sorted(rank, key=rank.get, reverse=True)[:300]]))
    rows = {r[0]: r for r in c.execute(f"select id,kind,ref,p,a,b,q,text from passage where id in ({','.join('?' * len(ids))})", ids)}
    names = titles()
    want = {stem(w) for w in words(q) if w not in STOP}
    out = []
    for i in ids:
        r = dict(zip(("id", "kind", "ref", "p", "a", "b", "q", "text"), rows[i]))
        if kinds and r["kind"] not in kinds:
            continue
        if sense(r["text"]) < .45:
            continue
        have = {stem(w) for w in words(r["text"])}
        r["cover"] = len(want & have) / max(1, len(want))
        name = {stem(w) for w in words(names.get(r["ref"], "") if r["kind"] not in ("manuscript", "catalogue") else "") if w not in STOP and len(w) > 2}
        r["score"] = rank[i] * (.6 + .4 * (r["q"] if r["q"] is not None else .7)) * (1 + r["cover"]) * (1 + .5 * (len(want & name) >= 2))
        out.append(r)
    out.sort(key=lambda r: -r["score"])
    if near:                                                         # both lists joined by position
        for n, r in enumerate(out):
            r["score"] = (1 / (5 + n) if rank[r["id"]] else 0) + 2 * near.get(r["id"], 0) + (rank[r["id"]] if rank[r["id"]] > .5 else 0) + (.7 * r["cover"] ** 3 if r["kind"] == "catalogue" else 0)      # a record that says it stays in front
        out.sort(key=lambda r: -r["score"])
    if raw:
        return out[:limit]
    seen, keep = {}, []
    for r in out:                                                    # no more than a few from one book
        k = (r["kind"], r["ref"])
        if seen.get(k, 0) < per and not any(r["kind"] == x["kind"] and r["ref"] == x["ref"] and r["p"] == x["p"] and r["a"] < x["b"] and x["a"] < r["b"] for x in keep):
            seen[k] = seen.get(k, 0) + 1
            keep.append(r)
        if len(keep) == limit:
            break
    return keep


def titles():
    if DB.exists() and _t.get("m") != (m := DB.stat().st_mtime):
        _t.update(m=m, t={str(i): t for i, t in sqlite3.connect(DB, timeout=30).execute("select id,title from doc")})
    return _t.get("t", {})


# ---------------------------------------------------------------- the model on this computer
def models():
    try:
        return [m["name"] for m in requests.get(OLLAMA + "/api/tags", timeout=2).json()["models"]]
    except (requests.RequestException, ValueError, KeyError):
        return []


def wake():
    """Start Ollama if it is installed and asleep."""
    global OLLAMA
    from . import translate
    m, own = models(), (translate.STORE / "manifests/registry.ollama.ai/library" / MODEL.replace(":", "/")).exists()
    if MODEL not in m and own and translate.wake():                  # a copy of this folder on another PC brings its own model
        OLLAMA = translate.URL
        m = models()
    if m:
        return m
    import os
    import shutil
    exe = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    exe = exe if os.path.exists(exe) else shutil.which("ollama")
    if exe:
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=QUIET)
        for _ in range(70):                                          # finding the graphics card takes about ten seconds
            time.sleep(.5)
            if m := models():
                return m
    return []


def chat(messages, gpu=True, model=MODEL, most=600, images=None):
    """Text of the answer, piece by piece."""
    if images:
        messages = [*messages[:-1], dict(messages[-1], images=images)]
    o = dict(temperature=0.1, num_predict=most, num_ctx=CONTEXT)
    if not gpu:
        o.update(num_gpu=0, num_thread=6)                            # training keeps the graphics card
    with requests.post(OLLAMA + "/api/chat", json=dict(model=model, messages=messages, options=o, stream=True, keep_alive=KEEP), stream=True, timeout=600) as r:
        if r.status_code != 200:
            raise ValueError("The language model could not start: " + r.text[:200])
        for l in r.iter_lines():
            if l:
                d = json.loads(l)
                if d.get("error"):
                    raise ValueError(d["error"])
                yield d.get("message", {}).get("content", "")


def loaded(model=MODEL):
    """The model lies ready in the memory of the graphics card."""
    try:
        return any(m["name"] == model and m.get("size_vram", 0) > .9 * m.get("size", 1) for m in requests.get(OLLAMA + "/api/ps", timeout=2).json()["models"])
    except (requests.RequestException, ValueError, KeyError):
        return False


def warm(model=MODEL):
    """Loads the model before the question comes."""
    if model in wake() and not loaded():
        try:
            requests.post(OLLAMA + "/api/chat", json=dict(model=model, messages=[], options=dict(num_ctx=CONTEXT), keep_alive=KEEP), timeout=60)
        except requests.RequestException:
            pass


def rest(model=MODEL):
    """The model gives its memory back."""
    try:
        requests.post(OLLAMA + "/api/generate", json=dict(model=model, keep_alive=0), timeout=5)
    except requests.RequestException:
        pass


# ---------------------------------------------------------------- what the catalogue says outright
ASKS = (("scribe", r"من\s+(?:هو\s+)?(?:الذي\s+)?(?:نسخ|ناسخ|كتب نسخة)|(?:متى|في أي سنة)\s+(?:نُ?سخ|كُ?تب)|تاريخ (?:نسخ|كتابة)|who copied|when was .* copied|copyist of"),
        ("about", r"(?:ما|ماهو|ما هو)\s+(?:هو\s+)?موضوع|(?:عم|عمّ|عما|عن ماذا|ماذا)\s+(?:يتحدث|يتناول|يبحث)|(?:حدثني|أخبرني|اخبرني|عرفني|معلومات)\s+(?:عن|ب)|what is .* about|tell me about"),
        ("author", r"من\s+(?:هو\s+)?(?:مؤلف|مصنف|صاحب|كاتب|ألف|الف|صنف)|who (?:wrote|is the author)|author of"),
        ("opening", r"^\W*(?:ما|ماهو|ما هو)\s+(?:هو\s+)?(?:أول|اول|بداية|مطلع)\s+(?:مخطوط|كتاب|رسالة|نسخة)|how does .* begin|opening (?:words )?of"),
        ("leaves", r"كم\s+(?:عدد\s+)?(?:ورقة|أوراق|اوراق|صفحة)|عدد (?:أوراق|اوراق)|how many (?:leaves|pages|folios)"),
        ("look", r"(?:ما|بأي)\s+(?:هو\s+)?(?:نوع\s+)?(?:خط|حبر)\s+(?:مخطوط|كتاب|رسالة|نسخة)|(?:script|ink) of"),
        ("marks", r"هل\s+(?:على|في|عليه|يوجد).*(?:ختم|تملك|أختام)|(?:stamp|owner).* (?:on|of)"))
SAYS = dict(ar=dict(record="هذا ما يذكره الفهرس عن هذا الكتاب:", scribe="{}", about="{}", author="المؤلف: {}", opening="أوله: {}", leaves="{}", look="{}", marks="{}", none="لا يذكر الفهرس ذلك لهذه النسخة."),
            en=dict(record="This is what the catalogue says about this book:", scribe="{}", about="{}", author="Author: {}", opening="It begins: {}", leaves="{}", look="{}", marks="{}", none="The catalogue does not say this for this copy."))


def records(q, called, most=4):
    """The catalogue records of the work a question names, best first, as passages"""
    if not called or not (N := named(q, called, 40)) or not (span := spans(["catalogue"])):
        return []
    from .text import skeleton
    title = lambda k: skeleton(called[k].split("/")[0])
    gloss = lambda s: any(w.lstrip("ال").startswith(skeleton("حاشي")) or w.startswith(skeleton("حواشي")) for w in map(skeleton, re.findall(r"[\u0600-\u06ff]+", s)))
    if any(gloss(called[k].split("/")[0]) == gloss(q) for k in N):   # a gloss on a book is not the book
        N = [k for k in N if gloss(called[k].split("/")[0]) == gloss(q)]
    cue, said = {skeleton(w) for w in "كتاب الكتاب مخطوط مخطوطة رسالة شرح حاشية مؤلف مصنف نسخ ناسخ نسخة موضوع المسمى بعنوان عنوان about of wrote copied".split()}, [skeleton(w) for w in re.findall(r"[^\W\d_]+", q)]
    own = lambda k: [w for w in map(skeleton, re.findall(r"[\u0600-\u06ff]+", called[k].split("/")[0])) if w not in cue and len(w) > 2]
    # a title of one word ("On knowledge") is meant only when the question calls it a book
    N = [k for k in N if len(own(k)) > 1 or any(b in own(k) and a in cue for a, b in zip(said, said[1:]))]
    if not N:
        return []
    c, out = sqlite3.connect(FIND, timeout=30), []
    for k in [k for k in N if len(title(k)) >= .9 * len(title(N[0]))][:most]:
        r = c.execute("select id,kind,ref,p,a,b,q,text from passage where id between ? and ? and ref=? limit 1", (*span[0], k)).fetchone()
        if r:
            out.append(dict(zip(("id", "kind", "ref", "p", "a", "b", "q", "text"), r)))
    return out


def copyist(d):
    L = [re.sub(r"^\W*(?:اسم\s+)?الناسخ\s*:?\s*", "", x).strip(" .،؛") for x in d.get("Notes", []) if re.match(r"\W*(?:اسم\s+)?الناسخ", x)]
    return [x for x in L if x][:1]


def quick(q, called, record):
    """Questions about one named manuscript whose answer stands word for word in its catalogue record -> (passages, sentences) or None"""
    what = [k for k, p in ASKS if re.search(p, q, re.I)]
    if len(what) != 1 or re.search(r"\sوما\s|\sولماذا|\sوكيف|\sوهل|\band (?:why|how|what)\b", q) or not (R := records(q, called)):
        return None
    what, say, found, out = what[0], SAYS[language(q)], [], []
    if what == "scribe":                                               # copies whose copyist or date is known come first
        known = lambda r: 2 * bool(copyist(record(r["ref"]))) + any(re.search(r"\d", x) for x in record(r["ref"]).get("Date", [])[:1])
        R = sorted(records(q, called, 12), key=lambda r: -known(r))[:4]
    for r in R:
        k = r["ref"]
        d = record(k)
        notes = d.get("Notes", [])
        v = dict(author=d.get("Author", [])[:1], about=[re.sub(r"\s*/\s*", " — ", x) for x in d.get("Title", [])[:1]],
                 scribe=[TELL[language(q)][a].format(x.strip(" .،=؛")) for a, x in [("scribe", y) for y in copyist(d)] + [("date", y) for y in d.get("Date", [])[:1] if re.search(r"\d", y)]],
                 opening=[re.sub(r"^\W*[اأآ]ّ?وله[^:]{0,12}:\s*", "", x) for x in notes if re.match(r"\W*[اأآ]ّ?وله", x)][:1],
                 leaves=[x for x in d.get("Size", []) if re.search(r"\d", x)][:1], look=d.get("Paper, ink and script", [])[:2],
                 marks=[y.strip() for x in d.get("Stamps and decoration", []) + d.get("Owners", []) + notes for y in re.split(r"(?<=[^\s.])\.+\s+", x) if re.search(r"(?<!\w)(?:ال)?(?:ختم|أختام|اختام|تملك)", y)][:4])[what]
        found.append(r)
        text = say[what].format(" ".join(x.strip(" ،؛.") + "." for x in dict.fromkeys(v))) if v else say["none"]
        out.append((text, d["call"][0]))
    if not out:
        return None
    same, parts = {}, []
    for n, (t, call) in enumerate(out, 1):
        same.setdefault(t, []).append((n, call))
    for t, L in same.items():
        which = ("، " if language(q) == "ar" else ", ").join(x for _, x in L)
        parts.append(dict(text=f"{t} ({which})" if len(same) > 1 else t, cited=[n for n, _ in L], share=1, ok=True))
    return found, parts + more([r["ref"] for r in found], record, language(q), what)


TELL = dict(ar=dict(about="عن الكتاب: {}", other="يُعرف أيضاً بعنوان {}", subject="موضوعه {}", works="يتصل بهذه الأعمال: {}", copy="النسخة {}: {}", date="تاريخها {}", scribe="ناسخها {}",
                    size="{}", look="{}", opening="أولها: «{}»", marks="{}", owners="{}"),
            en=dict(about="About the work: {}", other="also known as {}", subject="its subject is {}", works="connected with: {}", copy="Copy {}: {}", date="dated {}", scribe="copied by {}",
                    size="{}", look="{}", opening="it begins: “{}”", marks="{}", owners="{}"))


def more(refs, record, lang, asked):
    """What the catalogue says besides, word for word: one paragraph on the work, one on each copy"""
    say, D, out = TELL[lang], [record(k) for k in refs], []
    cut = lambda s, n=170: s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"
    tidy = lambda s: re.sub(r"\s+", " ", s).strip(" .،,؛;:/=")
    comma, stop = ("، ", "؛ ") if lang == "ar" else (", ", "; ")
    of = lambda name, most: list(dict.fromkeys(tidy(x) for d in D for x in d.get(name, []) if tidy(x)))[:most]
    bits = [say[k].format(comma.join(v)) for k, v in (("other", of("Other title", 2)), ("subject", of("Subject", 3)), ("works", of("About", 3))) if v]
    if bits:
        out.append(dict(text=say["about"].format(stop.join(bits)) + ".", cited=list(range(1, len(D) + 1)), share=1, ok=True))
    for n, d in enumerate(D, 1):
        notes = d.get("Notes", [])
        by = copyist(d)
        first = [cut(tidy(re.sub(r"^\W*[اأآ]ّ?وله[^:]{0,12}:\s*", "", x))) for x in notes if re.match(r"\W*[اأآ]ّ?وله", x)][:1]
        v = [say[k].format(cut(tidy(x))) for k, L in (("date", [x for x in d.get("Date", []) if re.search(r"\d", x)][:1]), ("scribe", by), ("size", d.get("Size", [])[:1]), ("look", d.get("Paper, ink and script", [])[:1]),
                                                     ("opening", first if asked != "opening" else []), ("owners", d.get("Owners", [])[:2] if asked != "marks" else []),
                                                     ("marks", d.get("Stamps and decoration", [])[:2] if asked != "marks" else [])) for x in L if tidy(x)]
        if v:
            out.append(dict(text=say["copy"].format(d["call"][0], stop.join(v)) + ".", cited=[n], share=1, ok=True))
    return out


def prompt(q, found, before=None, called=None, size=1100):
    """before: the question and answer just before this one. called: titles of the manuscripts, for the passages' labels."""
    names, lang = titles(), language(q)
    label = lambda r: names.get(r["ref"], "") if r["kind"] in KINDS else " ".join(x for x in (
        {"manuscript": "مخطوط", "catalogue": "فهرس المخطوطات"}.get(r["kind"], r["kind"]), (called or {}).get(r["ref"], "")) if x)
    body = "\n\n".join(f"[{n}] ({label(r)})\n{r['text'][:size]}" for n, r in enumerate(found, 1))
    ask = f"المقاطع:\n{body}\n\nالسؤال: {q}\nالجواب:" if lang == "ar" else f"Passages:\n{body}\n\nQuestion: {q}\nAnswer:"
    old = [dict(role="user", content=before["q"][:400]), dict(role="assistant", content=re.sub(r"\s*\[[\d,،\s]+\]", "", before["a"])[:700])] if before else []
    return [dict(role="system", content=RULES[lang]), *old, dict(role="user", content=ask)]


def refused(text):
    t = text.strip(" .\n[]0123456789")
    return len(t) < 60 and bool(re.search(r"لا يوجد|لا توجد|لم أجد|غير موجود|غير متوفر|\bNONE\b|not found|no answer", t))


def verify(text, found):
    """Sentences with how much of each is really in the passages it cites. English cannot be compared word by word."""
    out, S = [], []
    ref = r"(?:\s*\[[\d,،\s]+\][.]?)"
    for line in text.split("\n"):
        line, got = re.sub(r"^\s*(?:\d{1,2}[.)]|[-•*])\s+", "", line).replace("**", ""), []
        for s in re.findall(r"(?:[^.!؟?]|(?<=\d)\.(?=\d)|(?<=\bسم)\.|(?<=\bهـ)\.)+[.!؟?]*" + ref + "*", line):
            if got and not re.search(r"[^\W\d_]{2}.*[^\W\d_]{2}", re.sub(ref, "", s)):       # a scrap, not a sentence
                got[-1] += s
            elif s.strip():
                got.append(s)
        for i in range(len(got) - 2, -1, -1):                       # one source given after several sentences stands for all of them
            if not re.search(r"\[[\d,،\s]+\]", got[i]) and (m := re.search(ref + r"+\s*$", got[i + 1])):
                got[i] = got[i].rstrip() + " " + m.group().strip()
        S += got
    for s in S:
        cited = [int(x) for x in re.findall(r"\d+", " ".join(re.findall(r"\[([\d,،\s]+)\]", s)))]
        cited = [n for n in dict.fromkeys(cited) if 1 <= n <= len(found)]
        w = {stem(x) for x in words(re.sub(r"\[[\d,،\s]+\]", "", s)) if x not in STOP and len(x) > 2}
        have = {stem(x) for n in cited for x in words(found[n - 1]["text"])}
        near = lambda x: x in have or (len(x) > 3 and any(x in h or h in x for h in have if len(h) > 3))
        share = None if language(s) == "en" or len(w) < 3 else sum(near(x) for x in w) / len(w)
        out.append(dict(text=s.strip(), cited=cited, share=None if share is None else round(share, 2),
                        ok=None if share is None and cited else bool(cited) and (share or 0) >= .5))
    return out


def answer(q, kinds=(), gpu=True, before=None, called=None, record=None):
    """Events for the app: found passages, pieces of text, then the checked answer."""
    q = q.strip()[:500]
    if len(q) < 3:
        raise ValueError("Type a question first.")
    lang, missing = language(q), NOT_WRITTEN if kinds and set(kinds) <= set(HANDWRITTEN) else NOT_FOUND
    if record and called and "catalogue" in kinds and (r := quick(q, called, record)):
        yield dict(found=r[0])
        yield dict(done="\n".join(p["text"] for p in r[1]), none=False, parts=r[1])
        return
    # "and who copied it?" only makes sense together with the question before it
    short = before and len([w for w in words(q) if w not in STOP]) < 4
    found = find(f"{before['q']} {q}" if short else q, kinds, called=called)
    R = records(f"{before['q']} {q}" if short else q, called, 3) if record and "catalogue" in kinds else []
    if R:                                                            # the book the question names comes before everything else
        have_ = {r["ref"] for r in R}
        found = R + [r for r in found if not (r["kind"] == "catalogue" and r["ref"] in have_)][:8 - len(R)]
    yield dict(found=found)
    if not found:
        yield dict(done=missing[lang], none=True, parts=[])
        return
    have = wake()
    if not have:
        yield dict(done="", parts=[], error="The language model (Ollama) is not running, so here are the passages only.")
        return
    model, text = MODEL if MODEL in have else next((m for m in have if "vl" not in m), have[0]), ""
    for piece in chat(prompt(q, found, before, called) if gpu else prompt(q, found[:4], before, called, 550), gpu, model, 1100 if gpu else 500):
        text += piece
        yield dict(piece=piece)
    none = refused(text)
    if not none:                                                     # an answer, and then "there is none" after it
        text = re.sub(r"(?<=[.!؟\]])\s*(?:لا يوجد|لا توجد|NONE)[.\s]*$", "", text)
    parts = [] if none else verify(text, found)
    if R:                                                            # what the model says of a named book without a source is left out; the record speaks
        parts = [p for p in parts if p["cited"] and p["ok"] is not False]
        parts = parts or [dict(text=SAYS[lang]["record"], cited=[], share=1, ok=True)]
        parts, none = parts + more([r["ref"] for r in R], record, lang, ""), False
        text = "\n".join(p["text"] for p in parts)
    yield dict(done=missing[lang] if none else text.strip(), none=none, parts=parts)


# ---------------------------------------------------------------- measuring
QUESTIONS = ROOT / "data/questions.jsonl"


def make_questions(n=40, gpu=False):
    """Questions written from single well-read passages, so the right place is known."""
    import random
    c = sqlite3.connect(FIND)
    ids = [i for i, in c.execute("select id from passage where kind in ('books','journals','newspaper_articles') and q>.88 and length(text)>450")]
    random.Random(11).shuffle(ids)
    got = [c.execute("select kind,ref,p,text from passage where id=?", (i,)).fetchone() for i in ids[:n]]
    c.close()
    wake()
    with open(QUESTIONS, "a", encoding="utf-8") as f:
        for kind, ref, p, t in got:
            m = [dict(role="user", content="اقرأ المقطع واكتب سؤالاً واحداً محدداً بالعربية جوابه موجود في المقطع وحده. اذكر في السؤال الأسماء أو الموضوع حتى يُفهم وحده دون المقطع، ولا تقل «المقطع» أو «النص»، ولا تنقل عبارة كاملة. "
                      "اكتب السطر الأول: السؤال، والسطر الثاني: الجواب المختصر.\n\n" + t[:1000])]
            r = [x.strip() for x in "".join(chat(m, gpu, most=120)).split("\n") if x.strip()]
            if len(r) >= 2:
                strip = lambda x: re.sub(r"^\W*(?:السؤال|الجواب)[^:：]{0,12}[:：]\s*\W*", "", x).strip("* ")
                f.write(json.dumps(dict(q=strip(r[0]), a=strip(r[1]), kind=kind, ref=ref, p=p), ensure_ascii=False) + "\n")
                f.flush()


def measure_finding():
    L = [json.loads(l) for l in open(QUESTIONS, encoding="utf-8")]
    hit, t = {1: 0, 5: 0, 8: 0, 30: 0}, time.time()
    for x in L:
        r = find(x["q"], limit=30, per=30)
        place = next((n for n, y in enumerate(r, 1) if y["ref"] == x["ref"] and y["kind"] == x["kind"] and abs(y["p"] - x["p"]) <= 0), 99)
        for k in hit:
            hit[k] += place <= k
    return dict(questions=len(L), **{f"page in first {k}": round(v / len(L), 3) for k, v in hit.items()}, seconds=round((time.time() - t) / len(L), 2))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("q", nargs="?", default="")
    a.add_argument("--make", type=int, default=0)
    a.add_argument("--test", action="store_true")
    a = a.parse_args()
    if a.make:
        make_questions(a.make)
    if a.test:
        print(json.dumps(measure_finding(), indent=1))
    if a.q:
        for e in answer(a.q, gpu=False):
            print(json.dumps(e, ensure_ascii=False)[:3000] if "piece" not in e else e["piece"], end="" if "piece" in e else "\n", flush=True)

"""What the smart cursor points at on a page, and what it says there.

steps(page, facts, near)   a tour: each step has the places on the photo, a sentence in Arabic and in English, and its kind.
Every sentence is made from what the reader found or from a named book; the language model only answers a typed question (ask),
and then it must name the line it took the answer from.
"""

import re

RULED = {"sahih": ("وهو في أحد الصحيحين.", "It is in one of the two Sahih books.")}


def spot(line, a=0, b=None):
    """The box of a line, or of its words a..b: letters know where they stand along the line"""
    X, Y = [p[0] for p in line["poly"]], [p[1] for p in line["poly"]]
    l, t, r, d = min(X), min(Y), max(X), max(Y)
    if b is not None:
        W, k, C = {}, 0, line.get("chars") or []
        for c, x0, x1, *_ in C:
            if not c.strip():
                k += 1
            else:
                W.setdefault(k, []).extend((x0, x1))
        P = [x for i in range(a, b + 1) for x in W.get(i, [])]
        if P and len(W) == len((line.get("text") or "").split()):
            l, r = l + min(P) * (r - l), l + max(P) * (r - l)
    return [round(v) for v in (l, t, r, d)]


def short(s, n=26):
    W = str(s).split()
    return " ".join(W[:n]) + ("…" if len(W) > n else "")


def steps(p, f, near=None, about=None):
    """p: the page as read; f: facts of the page (server.wise_facts); near: the nearest manuscript; about: its kept summary"""
    L = {l["n"]: l for l in p["lines"] if l.get("poly")}
    words = [(l["n"], i) for l in p["lines"] for i, w in enumerate((l.get("fixed") or l["text"] or "").split())]
    boxes = lambda ns: [spot(L[n]) for n in ns if n in L][:4]
    out, body = [], [l for l in L.values() if l.get("text") and l.get("kind") != "margin"]
    if not body:
        return [dict(kind="start", lines=[], boxes=[[0, 0, *p["size"]]], ar="لم أستطع قراءة نص في هذه الصفحة.", en="I could not read any text on this page.")]
    add = lambda kind, lines, ar, en, B=None, **more: out.append(dict(kind=kind, lines=list(lines), boxes=B or boxes(lines), ar=ar, en=en, **more)) if B or boxes(lines) else None
    title = short(re.split(r"\s*/\s*", p["title"] or p["call"])[0], 12)
    A = [title and f"هذا مخطوط «{title}».", about and about.get("ar"), f"قرأت فيه {len(body)} سطراً. اتبعني."]
    B = [f"This is “{title}”.", about and about.get("en"), f"I read {len(body)} lines here. Follow me."]
    X = [v for l in body for v in spot(l)]
    add("start", [], " ".join(x for x in A if x), " ".join(x for x in B if x), [[min(X[0::4]), min(X[1::4]), max(X[2::4]), max(X[3::4])]])
    mid = []
    keep = lambda *a, **k: mid.append((a, k))
    for v in f["verses"][:3]:
        t = next(iter(v.get("tafsir") or []), None)
        keep("verse", v["lines"], f"هنا آية: {v['name']} {v['verse']}." + (f" في {t['book']['ar']}: «{short(t['text'])}»" if t else ""),
             f"A Quran verse is quoted here: {v['en']} {v['verse']}." + (f" {t['book']['en']} explains it; the Arabic is under Analysis." if t else ""), name=f"{v['sura']}:{v['verse']}")
    for h in f["hadith"][:3]:
        r, (ra, re_) = h.get("ruling"), ("لا يوجد حكم لعالم عليه في الكتب التي عندي.", "The books I have hold no scholar's ruling on it.")
        if r:
            ra, re_ = RULED.get(r.get("kind"), (f"وقال {r['by']['ar'] if isinstance(r.get('by'), dict) else 'الترمذي'}: «{short(r.get('text', ''), 12)}».", f"Its grading is quoted under Analysis."))
        at = f"ج {h['volume']}، ص {h['page']}" if h.get("volume") else f"ص {h['page']}" if h.get("page") else ""
        keep("hadith", h["lines"], f"هذا حديث أو قول وجدته في {h['book']['ar']}{'، ' + at if at else ''}. {ra}", f"I found this saying in {h['book']['en']}" + (f", vol. {h['volume']}, p. {h['page']}" if h.get("volume") else "") + f". {re_}")
    for x in f["people"][:4]:
        who = x.get("who")
        if not who or x["b"] >= len(words):
            continue
        ns = [n for n in x["lines"] if n in L]
        B = []
        for n in ns[:2]:
            I = [i for m, i in words[x["a"]:x["b"] + 1] if m == n]
            if I:
                B.append(spot(L[n], min(I), max(I)))
        name, died = short(re.sub(r"^[\[\]\d\s–.-]+", "", who["name"]), 9), who.get("died")
        keep("person", ns, f"هذا الاسم: {name}{f'، توفي سنة {died} هـ' if died else ''}. {short(who.get('text', ''), 18)}", f"This is a name: {name}{f', died {died} AH' if died else ''}.", B or None)
    for d in f.get("days", [])[:2]:
        keep("date", d["lines"], f"هنا تاريخ مكتوب: سنة {d['year']} هـ، أي {d['ce']} م.", f"A date is written here: {d['year']} AH, which is {d['ce']} CE.")
    for o in p.get("objects") or []:
        if o["kind"] in ("stamp", "decoration") and sum(k[0][0] == o["kind"] for k in mid) < 1:
            ar, en = ("هذا ختم، وقد يدل على من ملك المخطوط.", "This is a stamp. It may tell who owned the manuscript.") if o["kind"] == "stamp" else ("هذه زخرفة.", "This is decoration.")
            keep(o["kind"], [], ar, en, [o["box"]])
    red = [o for o in p.get("objects") or [] if o["kind"] == "red ink"]
    if red:
        big = sorted(red, key=lambda o: -(o["box"][2] - o["box"][0]))[:3]
        keep("red", [], "كتب الناسخ هذه الكلمات بالحمرة، وغالباً ما تكون رؤوس مسائل أو أسماء.", "The scribe wrote these words in red, which often marks a heading or a name.", [o["box"] for o in big])
    M = [l for l in L.values() if l.get("kind") == "margin" and len((l.get("text") or "").split()) > 1]
    if M:
        keep("margin", [m["n"] for m in M[:3]], f"وهنا كتابة في الهامش، {len(M)} من الأسطر. قد تكون تصحيحاً أو شرحاً.", f"There is writing in the margin here, {len(M)} lines. It may be a correction or a comment.")
    order = {l["n"]: i for i, l in enumerate(p["lines"])}
    mid.sort(key=lambda a: min([order.get(n, 9999) for n in a[0][1]] or [9998]))
    for a, k in mid[:12]:
        add(*a, **k)
    weak = min((l for l in body if len(l["text"].split()) > 3 and not l.get("fixed")), key=lambda l: l["conf"], default=None)
    if weak and weak["conf"] < .8:
        add("unsure", [weak["n"]], f"لست واثقاً من هذا السطر، فقد قرأته «{short(weak['text'], 12)}». صححه لي إن استطعت، فأتعلم منه.", "I am not sure of this line. If you can read it, correct it and I will learn from it.")
    if near:
        add("near", [], f"وأقرب مخطوط إليه في المعنى «{short(near['title'], 12)}» ({near['call']}).", f"The manuscript closest to it in meaning is “{short(near['title'], 12)}” ({near['call']}).", out[0]["boxes"], key=near["key"])
    return out


LIST = r"مذكور|أسماء|أعلام|الأشخاص|آي[ةا]|القرآن|حديث|أحاديث|\bnames?\b|mention|people|persons|verse|quran|hadith|saying"
FOREIGN = r"[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]+"
SAY = {"ar": "اقرأ هذه الأسطر من مخطوطة عربية (قرأها الحاسوب وفيها أخطاء)، ثم أجب عن سؤال القارئ في جملة أو جملتين بالعربية وحدها، معتمداً على الأسطر وحدها، واختم برقم السطر بين قوسين مثل [12]. إن كان السؤال لا علاقة له بها فقل إن الصفحة لا تذكر ذلك.",
       "en": "Read these lines of an Arabic manuscript (read by a computer, with errors), then answer the reader's question in one or two English sentences, from the lines alone, and end with the line number in brackets, like [12]. Never judge whether a hadith is authentic. If the question has nothing to do with them, say that the page does not mention it."}


def around(L, q, size=24):
    """The lines that share words with the question, and their neighbours; the opening lines when few do"""
    from .shelf import STOP, stem
    from .text import skeleton

    def st(s):
        out = set()
        for w in re.sub(r"[؟?.,،؛]", " ", s).split():
            k, bare = skeleton(w), re.sub(r"^[وفب]?(?:ال|لل)?(?=..)", "", w)
            if len(bare) == 3 and bare.endswith("ء"):                     # ماء is "ما" without its hamza, and would be lost
                out.add(bare)
            elif len(k) > 2 and k not in STOP:
                k = stem(k)
                out.add(k[:-1] if len(k) > 4 and k.endswith("ا") else k)   # طاهرا is طاهر
        return out
    Q = st(q)
    S, keep = [len(Q & st(t)) for _, t in L], set()
    for i in sorted(range(len(L)), key=lambda i: -S[i]):
        if not S[i] or len(keep) >= size:
            break
        keep |= set(range(max(0, i - 2), min(len(L), i + 3)))
    return [L[i] for i in sorted(keep)] if len(keep) > 3 else L[:40]


def known(f):
    """What the reader itself found, one line for the model to lean on"""
    P = [f"{x['who']['name'].split('،')[0]} [{x['lines'][0]}]" for x in f["people"] if x.get("who") and x["lines"]][:8]
    V = [f"{v['name']} {v['verse']} [{v['lines'][0]}]" for v in f["verses"] if v["lines"]][:6]
    H = [f"{h['book']['ar']} [{h['lines'][0]}]" for h in f["hadith"] if h["lines"]][:6]
    return "\n".join(f"{n}: " + "؛ ".join(L) for n, L in (("أشخاص وجدهم القارئ", P), ("آيات", V), ("أحاديث وأقوال من", H)) if L)


def ask(p, q, lang="ar", gpu=True, facts=None):
    """A typed question -> dict(ar, en, lines, boxes): the cursor goes where the answer stands"""
    import requests
    from . import ask as A
    have = A.wake()
    if not have:
        raise ValueError("The language model (Ollama) is not running, so there is no answer.")
    L = {l["n"]: l for l in p["lines"] if l.get("poly") and len((l.get("fixed") or l.get("text") or "").split()) > 2 and (l.get("fixed") or l["conf"] >= .55)}
    if not L:
        raise ValueError("Too little of this page could be read to answer.")
    page = "\n".join(f"[{n}] {t}" for n, t in around([(n, l.get("fixed") or l["text"]) for n, l in L.items()], q))
    ask_ = ("سؤال القارئ" if lang == "ar" else "Question") + ": " + q[:400]
    o = dict(temperature=.1, num_predict=300, num_ctx=A.CONTEXT, **({} if gpu else dict(num_gpu=0, num_thread=6)))
    send = lambda: requests.post(A.OLLAMA + "/api/chat", timeout=300, json=dict(model=A.MODEL if A.MODEL in have else have[0], options=o, stream=False, keep_alive=A.KEEP,
                      messages=[dict(role="user", content=f"{SAY[lang]}\n\n{page}\n\n{known(facts) if facts and re.search(LIST, q, re.I) else ''}\n{ask_}")]))
    r = send()
    r.raise_for_status()
    t = r.json()["message"]["content"]
    if re.search(FOREIGN, t) or len(re.findall(r"\w{2,}", t)) < 6:       # it slipped into Chinese, or said a bare word: once more
        o.update(temperature=.4, seed=7)
        r = send()
    r.raise_for_status()
    t = re.sub(r"[*#]+", "", r.json()["message"]["content"])
    ns = [n for n in dict.fromkeys(int(x) for x in re.findall(r"\[(\d+)", t)) if n in L][:2]
    a = re.sub(r"\s+", " ", re.sub(FOREIGN, " ", re.sub(r"\s*\[[\d\s،,\-–]+\]", "", t))).replace(" .", ".").strip()
    if r.json().get("done_reason") == "length":                      # cut off: up to the last full phrase
        a = re.sub(r"[،,.؛][^،,.؛]*$", "…", a)
    if len(a) < 4:
        raise ValueError("The answer was cut off. Ask a shorter question.")
    if re.search("لا تذكر|not mention", a) and len(a.split()) < 9:          # nothing to point at
        ns = []
    return dict(kind="answer", lines=ns, boxes=[spot(L[n]) for n in ns], ar=a, en=a)

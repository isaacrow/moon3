"""Reading aloud, and a talk between two hosts about an answer or a manuscript.

The voices are Microsoft's online ones (edge-tts): the words being read are sent to them, nothing else. The talk itself is
written on this computer, from the passages and the catalogue only; a sentence they do not support is marked, as in answers.
"""
from . import ROOT, vowels
import asyncio
import hashlib
import io
import json
import re
import threading

KEEP, MOST = ROOT / "cache/voice", 1500
E = "en-US-{}MultilingualNeural".format
# man, woman. Formal readers first. No Egyptian pair: the user heard dialect. (Andrew and Ava were left out: 5 to 15 seconds before they speak)
VOICES = dict(classic=("ar-SA-HamedNeural", "ar-SA-ZariyahNeural"), gulf=("ar-KW-FahedNeural", "ar-KW-NouraNeural"), iraq=("ar-IQ-BasselNeural", "ar-IQ-RanaNeural"),
              levant=("ar-JO-TaimNeural", "ar-JO-SanaNeural"), warm=(E("Brian"), E("Emma")))
WHO = dict(en=VOICES["warm"], fa=("fa-IR-FaridNeural", "fa-IR-DilaraNeural"), tr=("tr-TR-AhmetNeural", "tr-TR-EmelNeural"))
MARK = r"(?<![A-Za-z])MSP?\s?\d+(?:\.\d+)*(?!\d)"                      # the shelf mark of a manuscript: for the eye, never for the ear
HOSTS = dict(ar=("سارة", "طارق"), en=("Sara", "Tariq"))
_one = threading.Semaphore(3)


def tongue(t):
    ar, la = len(re.findall(r"[\u0600-\u06ff]", t)), len(re.findall(r"[A-Za-zÀ-ž]", t))
    if ar >= la:
        return "fa" if len(re.findall("[پچژگ]", t)) > max(2, ar * .015) else "ar"
    return "tr" if len(re.findall("[ğşıİŞĞ]", t)) > max(1, la * .01) else "en"


def clean(t):
    """What an ear needs: no numbers of passages, no shelf marks' brackets, no signs"""
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(rf"\(\s*{MARK}(?:\s*[،,]\s*{MARK})*\s*\)", " ", t)
    t = re.sub(rf"النسخة\s+{MARK}\s*:", "وفي نسخة:", t)
    t = re.sub(rf"\bCopy\s+{MARK}\s*:", "In one copy:", t)
    t = re.sub(rf"(?:(?:رقم|برقم|number|no\.)\s*)?{MARK}", " ", t)
    t = re.sub(r"(?<=\d)\s*[×xX]\s*(?=\d)", " في " if re.search(r"[\u0600-\u06ff]", t) else " by ", t)
    t = re.sub(r"(?<=\d)\s*[-–]\s*(?=\d)", " إلى " if re.search(r"[\u0600-\u06ff]", t) else " to ", t)
    t = t.replace("؛", "،")
    t = re.sub(r"\[[\s\d،,\u0660-\u0669]+\]", " ", t)
    t = re.sub(r"[*#`_~|=<>{}\[\]]", " ", t)
    t = re.sub(r"\.{2,}|…", ".", t)
    t = re.sub(r"(?<=\d)\s*هـ\.?", " هجرية", t)
    t = re.sub(r"(?<=\d)\s*سم\b\.?", " سنتيمتر", t)
    t = re.sub(r"\(\s*\)|(?<=[(])\s+|\s+(?=[).،,:؛])", "", re.sub(r"\s+", " ", t))
    return t.strip()


def speak(text, woman=False, voice="classic", rate=0):
    """-> MP3 and the moment of every word: [from, to, word], in milliseconds"""
    t = clean(text)[:MOST]
    if not re.search(r"\w", t):
        raise ValueError("There is nothing to read aloud here.")
    if tongue(t) == "ar" and vowels.ready():
        t = vowels.add(t)                                           # with its vowels the text is read, not guessed
    who = (WHO.get(tongue(t)) or VOICES.get(voice) or VOICES["classic"])[bool(woman)]
    f = KEEP / f"{hashlib.sha1(f'3|{who}|{rate}|{t}'.encode()).hexdigest()}.mp3"
    if f.exists() and f.with_suffix(".json").exists():
        return f.read_bytes(), json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
    import edge_tts

    async def run(who):
        b, W, s = io.BytesIO(), [], edge_tts.Communicate(t, who, rate=f"{rate:+d}%", boundary="WordBoundary").stream()
        while (c := await asyncio.wait_for(anext(s, None), 8)) is not None:                                  # a voice that keeps silent is not waited for
            if c["type"] == "audio":
                b.write(c["data"])
            else:
                W.append([c["offset"] // 10000, (c["offset"] + c["duration"]) // 10000, re.sub(f"[{vowels.SIGN}]", "", c["text"])])
        b = b.getvalue()
        # 48 kbit/s in frames of 24 ms and 144 bytes: the long silence after the last word is cut off
        return b[:(W[-1][1] + 330) // 24 * 144] if W and len(b) > 1000 else b, W
    b, W, spare = b"", [], VOICES["gulf" if who in VOICES["classic"] else "classic"][bool(woman)]
    for v in (who, spare if tongue(t) == "ar" else who):
        try:
            with _one:
                b, W = asyncio.run(asyncio.wait_for(run(v), 45))
        except Exception as e:
            print("voice:", v, type(e).__name__, flush=True)
        if len(b) >= 200:
            break
    if len(b) < 200:
        raise ValueError("The voice could not be reached. It needs the internet.")
    if v != who:                                                    # a stand-in is not kept under the other one's name
        return b, W
    KEEP.mkdir(parents=True, exist_ok=True)
    p = f.with_suffix(f".{threading.get_ident()}")
    p.write_bytes(b)
    f.with_suffix(".json").write_text(json.dumps(W, ensure_ascii=False), encoding="utf-8")
    p.replace(f)
    old = sorted(KEEP.glob("*.mp3"), key=lambda x: x.stat().st_mtime)
    for x in old[:-3000]:
        x.unlink(missing_ok=True)
        x.with_suffix(".json").unlink(missing_ok=True)
    return b, W


RULES = dict(
    ar="""أنت تكتب حديثاً إذاعياً دافئاً بالعربية الفصحى السهلة بين صديقين: سارة تسأل بفضول وتستوضح، وطارق باحث يحكي ويشرح.
- اكتب كما يتكلم الناس لا كما يُكتب التقرير: جمل قصيرة متفاوتة الطول، وتعجب واستفهام في مكانهما، ووقفات بالفواصل.
- كل سؤال ينبع مما قاله طارق قبله. ممنوع تكرار عبارات مثل: هل يمكن أن نعرف المزيد، هذا مثير للاهتمام، معلومات مهمة.
- حوّل الأرقام إلى معنى يُسمع: قل كم مضى على النسخ بالتقريب، ولا تسرد المقاسات. لا تذكر رقم المخطوط أبداً.
- كل ما يقوله طارق مأخوذ من المادة وحدها. لا تخترع اسماً ولا تاريخاً ولا حكماً ولا رأياً ليس فيها.
- اذكر التفاصيل بأعيانها: الأسماء والتواريخ والعناوين والعبارات. لا مجاملات ولا كلام عام.
- كل جولة تتناول أمراً جديداً. لا تكرر ما قيل.
- المادة قُرئت آلياً وقد تكون فيها حروف خاطئة: اترك ما ليس واضحاً.
- المثال الأول يريك الأسلوب فقط. لا تأخذ منه اسماً ولا خبراً ولا جملة.
- السنوات بعد اسم المؤلف هي سنوات حياته، لا سنة التأليف. المؤلف غير الناسخ، وتاريخ النسخ غير تاريخ التأليف. لا تقل إن الكتاب أُلِّف في سنة نسخه.
- لا تقتبس من نص الصفحة إلا عبارة قصيرة واضحة المعنى.
- جمل طبيعية تُسمع ولا تُقرأ، بلا رموز ولا أرقام مقاطع ولا نجوم.
- اكتب {n} جولة متبادلة، كل جولة من جملة إلى ثلاث، وبعضها قصير جداً. تبدأ سارة بالترحيب وذكر الموضوع، وتختم بخلاصة قصيرة.""",
    en="""You write a warm radio talk in English between two friends: Sara asks and wants to understand, Tariq is a researcher who tells and explains.
- Write as people speak, not as a report: short sentences of different lengths, contractions, a question or a surprise where it belongs.
- Every question grows out of what Tariq just said. Never use stock phrases such as "can you tell us more" or "that is fascinating".
- Turn numbers into something one can picture, and do not list measurements. Never mention a shelf number.
- Everything Tariq says comes from the material alone. Do not invent a name, a date, a judgement or an opinion.
- Give the details themselves: names, dates, titles, phrases. No compliments, no general talk.
- Every turn brings something new. Do not repeat.
- The material was read by machine and may have wrong letters: leave out what is not clear.
- The first example shows the manner only. Take no name, fact or sentence from it.
- The years after the author's name are the years of his life. The author is not the copyist, and the date of copying is not the date of writing: never say the book was written in the year it was copied.
- Natural sentences for the ear, no signs, no passage numbers.
- Write names of people and books in Latin letters, so that they can be read aloud in English.
- Write {n} turns of one to three sentences, some very short. Sara opens by greeting the listeners and naming the subject, and closes with a short summary.""")


SHOW = dict(                                                         # one example says more to a small model than ten rules
    ar=("""الموضوع: تحفة الأصحاب

المادة:
عنوان الكتاب: تحفة الأصحاب
مؤلف الكتاب وسنوات حياته: أبو حامد الغرناطي، 473-565 هجري
تاريخ نسخ هذه النسخة بيد الناسخ (وليس تاريخ التأليف): 1101 هـ
ملاحظات الفهرس: الناسخ: يوسف الحلبي. نقص من آخره ورقتان
من ملك هذه النسخة أو استعارها: تملكها أحمد الموصلي سنة 1150 هـ
الموضوع: الجغرافيا والعجائب""", [
        ("سارة", "أهلاً بكم. أمامي اليوم صفحة صفراء، وحبر ما زال أسود كأنه كُتب أمس. طارق، ماذا نرى هنا؟"),
        ("طارق", "نرى كتاب رحّالة يا سارة! اسمه تحفة الأصحاب، وصاحبه أبو حامد الغرناطي، رجل عاش بين القرنين الخامس والسادس للهجرة، وكتب في الجغرافيا وعجائبها."),
        ("سارة", "لحظة. إذن هذه الورقة نفسها عمرها تسعة قرون؟"),
        ("طارق", "لا، وهنا الجميل في الأمر. الكتاب قديم، أما هذه النسخة فكتبها ناسخ اسمه يوسف الحلبي سنة ألف ومئة وواحد. أي بعد المؤلف بأكثر من خمسة قرون."),
        ("سارة", "خمسة قرون، وما زال الناس ينسخونه!"),
        ("طارق", "وما زالوا يقتنونه أيضاً. بعد نحو خمسين سنة نجد اسم أحمد الموصلي، كتب بيده أنه يملكه."),
        ("سارة", "وهل وصلنا الكتاب كاملاً؟"),
        ("طارق", "للأسف لا. ضاعت من آخره ورقتان، فلا نعرف من هذه النسخة كيف ختم الناسخ عمله."),
        ("سارة", "كتاب سافر صاحبه، ثم سافر هو من يد إلى يد. شكراً لك يا طارق، وإلى صفحة أخرى.")]),
    en=("""Subject: Tuhfat al-Ashab

Material:
عنوان الكتاب: تحفة الأصحاب
مؤلف الكتاب وسنوات حياته: أبو حامد الغرناطي، 473-565 هجري
تاريخ نسخ هذه النسخة بيد الناسخ (وليس تاريخ التأليف): 1101 هـ
ملاحظات الفهرس: الناسخ: يوسف الحلبي. نقص من آخره ورقتان
الموضوع: الجغرافيا والعجائب""", [
        ("Sara", "Hello, everyone. I've got a yellowed page in front of me, and the ink is still black, as if it dried yesterday. Tariq, what are we looking at?"),
        ("Tariq", "A traveller's book, Sara! It's called Tuhfat al-Ashab. Abu Hamid al-Gharnati wrote it, a man who loved geography and its wonders."),
        ("Sara", "Hang on. So this sheet itself is nine centuries old?"),
        ("Tariq", "No, and that's the lovely part. The book is that old. This copy was written out by Yusuf al-Halabi, more than five hundred years after the author."),
        ("Sara", "Five hundred years, and people were still copying it!"),
        ("Tariq", "They were. Sadly, the last two leaves are gone, so this copy doesn't tell us how he finished."),
        ("Sara", "A book that kept on travelling. Thank you, Tariq, and see you all at the next page.")]))


STOCK = re.compile(r"[^.!?؟]*(?:مثير(?:ة)? للاهتمام|معلومات (?:مهمة|قيمة|ثمينة|مفيدة)|fascinating|interesting to (?:hear|know))[^.!?؟]*[.!?؟]+\s*")


def talk(topic, facts, lang, gpu=True):
    """Yields dict(speaker, woman, text, ok) one by one, as they are written"""
    import requests
    from . import ask
    facts, topic = (re.sub(MARK, "", x) for x in (facts, topic))
    facts = facts.strip()[:4200 if gpu else 2000]
    if len(facts) < 60:
        raise ValueError("There is too little here to talk about.")
    n = 14 if len(facts) > 2500 else 10 if len(facts) > 900 else 6
    sara, tariq = HOSTS[lang]
    shape = dict(type="array", minItems=n - 2, maxItems=n + 2, items=dict(type="object", properties=dict(speaker=dict(type="string", enum=[sara, tariq]), text=dict(type="string")), required=["speaker", "text"]))
    ask_ = f"الموضوع: {topic}\n\nالمادة:\n{facts}" if lang == "ar" else f"Subject: {topic}\n\nMaterial:\n{facts}"
    o = dict(temperature=.45, repeat_penalty=1.12, num_predict=2600, num_ctx=ask.CONTEXT)
    if not gpu:
        o["num_gpu"] = 0
    try:
        r = requests.post(ask.OLLAMA + "/api/chat", stream=True, timeout=600, json=dict(model=ask.MODEL, format=shape, options=o, keep_alive=ask.KEEP, messages=[
            dict(role="system", content=RULES[lang].format(n=n)), dict(role="user", content=SHOW[lang][0]),
            dict(role="assistant", content=json.dumps([dict(speaker=a, text=b) for a, b in SHOW[lang][1]], ensure_ascii=False)), dict(role="user", content=ask_)]))
        r.raise_for_status()
    except requests.RequestException:
        raise ValueError("The language model (Ollama) is not running, so the talk cannot be written.") from None
    have, text, at, said = {ask.stem(x) for x in ask.words(facts + " " + topic)}, "", 0, set()
    read = json.JSONDecoder()
    for l in r.iter_lines():
        if not l:
            continue
        text += json.loads(l).get("message", {}).get("content", "")
        while (i := text.find("{", at)) >= 0:
            try:
                t, at = read.raw_decode(text, i)
            except ValueError:
                break
            s = re.sub(r"\s+", " ", t["text"]).strip()
            if lang == "ar":
                s = re.sub(r"[A-Za-z](?=[\u0600-\u06ff])", "", s)       # a stray Latin letter stuck to an Arabic word
            s = re.sub(r"\s+", " ", re.sub(MARK, "", s)).strip()
            s = re.sub(r"[،,]?\s*و?مقاس[^.!?؟،]*", "", s).strip() or s     # sizes mean nothing to an ear
            s = STOCK.sub("", s).strip() or s                        # empty politeness, when something else is left
            if len(s) < 4 or s in said:
                continue
            said.add(s)
            w = {ask.stem(x) for x in ask.words(s) if x not in ask.STOP and len(x) > 2}
            near = sum(x in have or (len(x) > 3 and any(x in h or h in x for h in have if len(h) > 3)) for x in w)
            yield dict(speaker=t["speaker"], woman=t["speaker"] == sara, text=s, ok=None if (t["speaker"] == sara and (len(said) == 1 or re.search("[؟?]", s))) or re.search("المستمع|الرحب|شكر|listeners|thank you", s, re.I) and not re.search(r"\d", s) or lang == "en" or len(w) < 4 else near / len(w) >= .4)
    if not said:
        raise ValueError("The talk could not be written. Try again.")

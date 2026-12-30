"""What a page says, as a map: who or what -> does what -> to whom or what, each with the line it stands on.

The language model proposes, the page decides: a fact stays only if its words are really on that line or beside it.
"""
import json
import re

from . import ROOT
from .text import skeleton

KEPT = ROOT / "cache/says"
ASK = ("أنت خبير بالمخطوطات العربية. أمامك أسطر صفحة مخطوطة قرأها الحاسوب وفيها أخطاء، وكل سطر مرقم. استخرج ما تقوله الصفحة على هيئة حقائق قصيرة:\n"
       "who: صاحب الفعل أو الشيء الموصوف (اسم من كلمة إلى أربع)\ndoes: الفعل أو العلاقة (من كلمة إلى ثلاث)\nwhat: ما وقع عليه الفعل أو الحكم أو الوصف (من كلمة إلى خمس)\nline: رقم السطر\n"
       "انقل الكلمات كما هي في السطر ولا تضف شيئاً من عندك. لا تكتب سلاسل الرواة (فلان عن فلان)، بل ما قيل وما حُكم به وما وُصف. لا تجعل who ضميراً، بل الاسم الذي يعود إليه. إن تكرر الشيء نفسه فاكتبه بالكلمة نفسها في كل مرة. اترك ما لا معنى له. من خمس حقائق إلى أربع عشرة.")
ONE = dict(type="object", required=["who", "does", "what", "line"], properties=dict(who=dict(type="string"), does=dict(type="string"), what=dict(type="string"), line=dict(type="integer")))
FORM = dict(type="object", required=["facts"], properties=dict(facts=dict(type="array", maxItems=14, items=ONE)))
EMPTY = {skeleton(w) for w in "هو هي هم هما ذلك هذا هذه تلك الذي التي الذين ما من انه انها كان قال قد في على عن الى به بها له لها فيه منه و او ثم".split()}


def _words(s):
    return [w for w in (skeleton(x) for x in s.split()) if w]


def stands(part, there):
    """Are the words of a part of a fact really there? One letter may differ in a longer word. there: bare words of the lines"""
    from .text import distance
    W = [w for w in _words(part) if len(w) > 1]
    if not W:
        return False
    core = lambda w: re.sub(r"^(?:وال|فال|بال|كال|لل|ال|و|ف|ب|ل)(?=...)", "", w)
    T = {core(w) for w in there}
    ok = sum(core(w) in T or len(w) > 4 and any(abs(len(t) - len(core(w))) < 2 and distance(t, core(w)) < 2 for t in T) for w in W)
    return ok >= max(1, round(.75 * len(W)))


LOOSE = {skeleton(w) for w in "حتى عن من في على الى ثم او ان قال قد و الذي التي لا ما عم بن ابن".split()}
CHAIN = {skeleton(w) for w in "عن عم حدثنا حدثني اخبرنا اخبرني روى يروي سمع سمعت".split()}


def tidy(s):
    """Without the small words left hanging at the end"""
    W = s.split()
    while W and skeleton(W[-1]) in LOOSE:
        W.pop()
    return " ".join(W)


def real(*parts, least=60):
    """Every word is one the typed books know well: a misread word makes no fact"""
    from . import lore
    if not lore.ready():
        return True
    m = lore.load()
    return all(m["n"][m["ids"].get(lore.fold(w), 0)] >= least for p in parts for w in lore.WORD.findall(p))


def checked(facts, lines):
    """The facts whose words stand on their line (or the next to it), each once -> [{who, does, what, line}]"""
    at = {n: i for i, (n, _) in enumerate(lines)}
    out, seen = [], set()
    for f in facts:
        f = {k: re.sub(r"[\u2e80-\u9fff\uff00-\uffef\[\]\"«»]+", "", str(v)).strip(" .،:-") if k != "line" else v for k, v in f.items()}
        f["who"], f["what"], f["does"] = tidy(f["who"]), tidy(f["what"]), f["does"].strip()
        i, a, b = at.get(f["line"]), "".join(_words(f["who"])), "".join(_words(f["what"]))
        if i is None or not f["does"] or a == b or a in EMPTY or b in EMPTY or len(a) < 2 or len(b) < 2 or len(f["who"].split()) > 6 or len(f["what"].split()) > 8:
            continue
        if {skeleton(w) for w in f["does"].split()} & CHAIN or not real(f["who"], f["what"], f["does"]):      # who heard it from whom is not what the page says
            continue
        there = [w for _, t in lines[max(0, i - 1):i + 2] for w in _words(t)]
        if (a, b) in seen or not (stands(f["who"], there) and stands(f["what"], there) and stands(f["does"], there)):
            continue
        seen.add((a, b))
        out.append(f)
    return out


def web(facts):
    """Facts -> {nodes: [{id, name, n}], ties: [{a, b, says, line}]}; the same thing named twice is one node"""
    name = lambda s: re.sub(r"^(?:و|ف)?ال(?=...)", "", "".join(_words(s)))
    nodes, ties = {}, []
    for f in facts:
        ab = []
        for s in (f["who"], f["what"]):
            k = name(s)
            nodes.setdefault(k, dict(id=k, name=s, n=0))["n"] += 1
            ab.append(k)
        if ab[0] != ab[1]:
            ties.append(dict(a=ab[0], b=ab[1], says=f["does"], line=f["line"]))
    return dict(nodes=list(nodes.values()), ties=ties)


def ask(lines, gpu=True):
    """lines: [(number, text)] -> checked facts"""
    import requests
    from . import ask as A
    have = A.wake()
    if not have:
        raise ValueError("The language model (Ollama) is not running.")
    o = dict(temperature=.1, num_predict=1100, num_ctx=A.CONTEXT, **({} if gpu else dict(num_gpu=0, num_thread=4)))
    got = []
    for part in [lines[i:i + 45] for i in range(0, min(len(lines), 135), 45)]:      # a full page in parts: the model loses the line numbers of a long one
        page = "\n".join(f"[{n}] {t}" for n, t in part)[:4200]
        r = requests.post(A.OLLAMA + "/api/chat", timeout=300, json=dict(model=A.MODEL if A.MODEL in have else have[0], format=FORM, options=o, stream=False, keep_alive=A.KEEP,
                          messages=[dict(role="system", content=ASK), dict(role="user", content=page)]))
        r.raise_for_status()
        try:
            got += json.loads(r.json()["message"]["content"])["facts"]
        except (ValueError, KeyError):                               # cut off in the middle
            continue
    return checked(got, lines), len(got)


def page(key, p, gpu=True):
    """-> the map of a page; made once, again when the reading changes. p: what server.read gives"""
    import hashlib
    L = [(l["n"], l["fixed"] or l["text"]) for l in p["lines"] if len((l["fixed"] or l["text"]).split()) > 2 and (l["fixed"] or l["conf"] > .7)]
    v, f = hashlib.md5(("2" + repr(L)).encode()).hexdigest(), KEPT / f"{key}.json"
    if f.exists() and (d := json.loads(f.read_text(encoding="utf-8")))["v"] == v:
        return d["map"]
    facts, said = ask(L, gpu) if L else ([], 0)
    out = dict(web(facts), said=said, kept=len(facts))
    KEPT.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dict(v=v, map=out), ensure_ascii=False), encoding="utf-8")
    return out

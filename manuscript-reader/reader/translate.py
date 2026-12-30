"""Read a page and translate it while it is being looked at: Arabic, Persian or Ottoman Turkish into Arabic, English, ...

The page is cut into short passages of a few lines, because a line of a manuscript is rarely a whole sentence.
Where the page matches a typed book closely, the printed words are translated instead of the reading: they hold fewer mistakes.
Everything runs on this computer. Finished passages are kept in data/translations.db.
"""
from . import QUIET, ROOT
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time

import requests

from .tongue import tell

DB = ROOT / "data/translations.db"
STORE, PORT = ROOT / "models/ollama", 11435                          # C: is full, so this Ollama keeps its models on D:
URL = f"http://127.0.0.1:{PORT}"
PICK = ("hy-mt3:7b",)                          # best first. The 4b invents text: never use it
SOURCE = {"en": ("English", "en"), "ar": ("Arabic", "ar"), "fa": ("Persian", "fa"), "tr": ("Ottoman Turkish", "tr")}
TARGET = {"ar": ("Arabic", "ar"), "en": ("English", "en"), "tr": ("Turkish", "tr"), "fa": ("Persian", "fa")}
LINES = 4
_one = threading.Lock()


def models():
    try:
        return [m["name"] for m in requests.get(URL + "/api/tags", timeout=2).json()["models"]]
    except (requests.RequestException, ValueError, KeyError):
        return None                                                 # not running, which is not the same as running with nothing in it


def wake():
    if (m := models()) is not None:
        return m
    exe = next((p for p in (str(ROOT / "ollama/ollama.exe"), os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"), shutil.which("ollama") or "") if os.path.exists(p)), "")
    if os.path.exists(exe) and STORE.exists():
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=QUIET,
                         env=dict(os.environ, OLLAMA_MODELS=str(STORE), OLLAMA_HOST=f"127.0.0.1:{PORT}", OLLAMA_MAX_LOADED_MODELS="1"))
        for _ in range(70):
            time.sleep(.5)
            if (m := models()) is not None:
                return m
    return []


def language(text, said=()):
    """said: what the catalogue names. The letters decide between those; one language named alone is believed."""
    k, sure = tell(text)
    if len(re.sub(r"\W", "", text)) < 40:                           # too little writing to tell
        return (said[0] if said else "ar"), False
    if said and k not in said:
        return (said[0], True) if len(said) == 1 else (k, False)
    return k, sure > .08


def passages(lines, printed=None):
    """[{n: [line numbers], text, printed, low}] from the page's lines, in reading order."""
    out, printed = [], printed or {}
    L = [(l["n"], bool(printed.get(l["n"])) and not l.get("fixed"), l.get("fixed") or printed.get(l["n"]) or l["text"], l.get("conf") or 0, l.get("fixed"))
         for l in lines if (l.get("fixed") or l["text"] or "").strip()]
    for i in range(0, len(L), LINES):
        g = L[i:i + LINES]
        if len(L) - i - LINES == 1:                                 # no lonely last line
            g = L[i:]
        out.append(dict(n=[x[0] for x in g], text=" ".join(x[2].strip() for x in g), printed=sum(x[1] for x in g) * 2 > len(g),
                        low=sum(x[3] < .78 and not x[1] and not x[4] for x in g) * 2 >= len(g)))
        if len(g) > LINES:
            break
    return out


def prompt(model, text, src, to, before=""):
    s, t = SOURCE[src], TARGET[to]
    if "gemma" in model:
        return (f"You are a professional {s[0]} ({s[1]}) to {t[0]} ({t[1]}) translator. Your goal is to accurately convey the meaning and nuances of the original "
                f"{s[0]} text while adhering to {t[0]} grammar, vocabulary, and cultural sensitivities.\nProduce only the {t[0]} translation, without any additional "
                f"explanations or commentary. Please translate the following {s[0]} text into {t[0]}:\n\n\n{text}")
    if src == "en":
        return f"Translate the following segment into {t[0]}, without additional explanation.\n\n{text}"
    about = f"A passage of an old manuscript in {s[0]}, written in Arabic letters and read by a computer, so some letters may be wrong." + (f" The passage before it: {before}" if before else "")
    return (f"[Background Information]\n{about}\n\nPlease translate the following text into {t[0]}, taking the provided background information into consideration. "
            f"Only output the translated result without any additional explanation.\n\n[Source Text]\n{text}")


def say(model, text, src, to, before="", gpu=True):
    o = dict(temperature=0, num_predict=60 + 3 * len(text.split()) * 2, num_ctx=2048, repeat_penalty=1.1)
    if not gpu:
        o.update(num_gpu=0, num_thread=6)                            # training keeps the graphics card
    with requests.post(URL + "/api/chat", json=dict(model=model, messages=[dict(role="user", content=prompt(model, text, src, to, before))],
                                                    options=o, stream=True, keep_alive="3m"), stream=True, timeout=300) as r:
        if r.status_code != 200:
            raise ValueError("The translator could not start: " + r.text[:200])
        for l in r.iter_lines():
            if l:
                d = json.loads(l)
                if d.get("error"):
                    raise ValueError(d["error"])
                yield d.get("message", {}).get("content", "")


def useless(source, got):
    """The model handed the text back, or went round in circles."""
    a, b = set(source.split()), got.split()
    if not b:
        return True
    return sum(w in a for w in b) / len(b) > .7 or (len(b) > 24 and len(set(b)) / len(b) < .3)


def store():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("create table if not exists done(id text primary key, src text, dst text, model text, text text, at int) without rowid")
    return c


def run(lines, to, said=(), src=None, printed=None, gpu=True):
    """Events: the plan, then each passage as it is written, then its end."""
    if to not in TARGET or (src and src not in ("ar", "fa", "tr")):
        raise ValueError("That language is not offered")
    P = passages(lines, printed)
    if not P:
        raise ValueError("No writing was found on this page.")
    found, sure = language(" ".join(l.get("fixed") or l["text"] or "" for l in lines), said)
    src = src or found
    yield dict(plan=[dict(n=p["n"], printed=p["printed"], low=p["low"]) for p in P], src=src, sure=sure, to=to, slow=not gpu)
    if src == to:
        yield dict(done=True, same=True)
        return
    have = wake()
    model = next((m for want in PICK for m in have if m.startswith(want)), None)
    if not model:
        yield dict(error="No translator was found on this computer.", done=True)
        return
    c, before = store(), ""
    for i, p in enumerate(P):
        k = hashlib.sha1(f"{model}|{src}|{to}|{p['text']}".encode()).hexdigest()
        r = c.execute("select text from done where id=?", (k,)).fetchone()
        if r:
            yield dict(i=i, text=r[0], end=True)
        else:
            with _one:                                              # one at a time keeps the computer usable
                got = text = ""
                if (src, to) == ("tr", "ar"):                       # straight into Arabic it only hands the Ottoman back, so it goes by way of English
                    text = "".join(say(model, p["text"], src, "en", before, gpu))
                for x in say(model, text or p["text"], "en" if text else src, to, "" if text else before, gpu):
                    got += x
                    yield dict(i=i, piece=x)
            got = got.strip()
            if useless(p["text"], got):
                yield dict(i=i, text="", end=True, failed=True)
            else:
                c.execute("insert or replace into done values(?,?,?,?,?,?)", (k, src, to, model, got, int(time.time())))
                c.commit()
                yield dict(i=i, text=got, end=True)
        before = p["text"][-160:]
    yield dict(done=True)


def fetch(name):
    """Bring a model from the official Ollama library to D:. Goes on where it stopped."""
    wake()
    for turn in range(30):
        try:
            with requests.post(URL + "/api/pull", json=dict(model=name, stream=True), stream=True, timeout=120) as r:
                shown = 0
                for l in r.iter_lines():
                    d = json.loads(l or b"{}")
                    if d.get("error"):
                        raise OSError(d["error"])
                    if d.get("total") and time.time() - shown > 30:
                        shown = time.time()
                        print(name, f"{d.get('completed', 0) / d['total']:.0%} of {d['total'] / 1e9:.1f} GB", flush=True)
            print(name, "is here", flush=True)
            return
        except (OSError, requests.RequestException, ValueError) as e:
            print("again:", str(e)[:150], flush=True)
            time.sleep(10)
            wake()
    raise SystemExit(1)


if __name__ == "__main__":
    import sys
    fetch(sys.argv[1])

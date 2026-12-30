"""The app from outside this room: a private web link, and a Telegram bot that sends it and takes in files.

- The link is a Cloudflare quick tunnel to a second door of the app (port 8791). That door opens only for a browser
  that came through the whole link, key included. Every new link has a new key; the old one stops working.
- The bot answers one person only: the one who opened the pairing link shown in the app.
- The bot's token is kept in data/outside.json, locked with this Windows account, and is never shown again.
"""
from . import QUIET, ROOT, WINDOWS
import base64
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

CLOUD = os.environ.get("READER_CLOUD")                            # the address of a rented machine (RunPod); empty on the PC
FILE, DOOR = ROOT / "data/outside.json", int(os.environ.get("READER_PORT", 8790)) + 1
API = "https://api.telegram.org"
MOST = 20_000_000                                                   # Telegram gives a bot no larger file
_lock = threading.RLock()
_hands = {}                                                         # what the server lends: receive(name, body), show(), lines(key), name()
now = dict(url=None, key=None, state="off", error=None, bot=None)    # as it is this moment; the key is never written to the disk
_run = dict(gen=0, proc=None, code=None, watch=[])


# ---------------------------------------------------------------- what is kept
def _dpapi(data, lock):
    """Locks or opens a secret with the signed-in Windows account"""
    if not WINDOWS:
        raise ValueError("Discord and Telegram are set up on the PC, not on a rented machine.")
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]
    buf, out = ctypes.create_string_buffer(data, len(data)), Blob()
    a = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    f = ctypes.windll.crypt32.CryptProtectData if lock else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(a), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows could not lock or open the saved token.")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(out.p, ctypes.c_void_p))


def kept():
    with _lock:
        try:
            return json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}


def keep(**new):
    with _lock:
        d = {k: v for k, v in dict(kept(), **new).items() if v is not None}
        p = FILE.with_suffix(".part")
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        p.replace(FILE)
        return d


def token():
    t = kept().get("token")
    try:
        return _dpapi(base64.b64decode(t), False).decode() if t else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- Telegram
def call(method, tok=None, wait=30, **args):
    tok = tok or token()
    if not tok:
        raise ValueError("Paste the bot token first.")
    q = urllib.request.Request(f"{API}/bot{tok}/{method}", json.dumps(args).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(q, timeout=wait) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:                             # never let the address, which holds the token, into a message
        code = e.code
    except (OSError, ValueError, KeyError):
        code = 0
    raise ValueError({401: "Telegram does not know this token. Copy it again from BotFather.", 404: "Telegram does not know this token. Copy it again from BotFather.",
                      409: "Another program is using this bot. Make a new bot for this app."}.get(code, "This computer cannot reach Telegram. The network may block it; a VPN on this computer helps."))


def set_token(t):
    t = t.strip()
    if not re.fullmatch(r"\d{5,}:[\w-]{30,}", t):
        raise ValueError("That is not a bot token. It looks like 123456:ABC and comes from BotFather.")
    me = call("getMe", t)
    keep(token=base64.b64encode(_dpapi(t.encode(), True)).decode(), bot=me["username"], owner=None, offset=None)
    restart()


def discord(text, hook=None):
    """Writes into the one channel whose webhook was pasted"""
    if not hook:
        try:
            hook = _dpapi(base64.b64decode(kept()["hook"]), False).decode()
        except (KeyError, OSError, ValueError):
            return False
    q = urllib.request.Request(hook, json.dumps(dict(content=text[:1900], flags=4, allowed_mentions=dict(parse=[]))).encode(), {"Content-Type": "application/json", "User-Agent": "curl/8"})
    try:
        urllib.request.urlopen(q, timeout=30).close()
        return True
    except urllib.error.HTTPError as e:                             # the address is a secret too: it never gets into a message
        code = e.code
    except OSError:
        code = 0
    raise ValueError("Discord does not know this webhook. Copy it again." if code in (400, 401, 403, 404) else "This computer cannot reach Discord right now.")


def set_hook(t):
    t = t.strip()
    if not re.fullmatch(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]{30,}", t):
        raise ValueError("That is not a Discord webhook URL. It begins with https://discord.com/api/webhooks/")
    discord("Connected. The link to the manuscripts comes here every time the PC starts.\nتم الربط. يصل رابط المخطوطات إلى هنا كلما بدأ الحاسوب.", t)
    keep(hook=base64.b64encode(_dpapi(t.encode(), True)).decode())
    if address():
        discord(link_text())


SAY = {
    "paired": ("Connected. Send me a photo or a PDF of a manuscript and I add it to the collection.", "تم الربط. أرسل إليّ صورة أو ملف PDF لمخطوط فأضيفه إلى المجموعة."),
    "link": ("Your private link. Do not share it: whoever has it can use the app.\n{0}", "رابطك الخاص. لا تشاركه مع أحد: من يملكه يستطيع استخدام التطبيق.\n{0}"),
    "nolink": ("The link is not ready yet. I send it as soon as it is.", "الرابط غير جاهز بعد. سأرسله حالما يجهز."),
    "help": ("Send a photo or a PDF. /link gives the link to the app.", "أرسل صورة أو ملف PDF. الأمر /link يعطيك رابط التطبيق."),
    "big": ("Telegram lets me take files up to 20 MB only. Add this one in the app: /link", "لا يسمح لي تيليجرام إلا بملفات حتى 20 ميغابايت. أضف هذا الملف من التطبيق: /link"),
    "added": ("{0}\nAdded, pages: {1}. {2}%", "{0}\nأُضيف، عدد الصفحات: {1}. {2}%"),
    "done": ("{0}\nRead. Pages: {1}.", "{0}\nقُرئ. عدد الصفحات: {1}."),
    "failed": ("{0}\nThis file could not be added. {1}", "{0}\nتعذرت إضافة هذا الملف. {1}"),
}


def say(what, *a):
    return SAY[what][kept().get("lang", "en") == "ar"].format(*a)


def send(text, **more):
    o = kept().get("owner")
    return call("sendMessage", chat_id=o, text=text[:4000], link_preview_options=dict(is_disabled=True), **more) if o else None


def address(key=None):
    return f"{now['url']}/k/{now['key']}" + (f"#{urllib.parse.quote(key)}" if key else "") if now["url"] else None


def link_text():
    name = _hands.get("name", str)()
    return say("link", (name + "\n" if name else "") + address())


def send_link():
    send(link_text() if address() else say("nolink"))


def fetch(file_id):
    f = call("getFile", file_id=file_id)
    q = f"{API}/file/bot{token()}/{urllib.parse.quote(f['file_path'])}"
    try:
        with urllib.request.urlopen(q, timeout=120) as r:
            b = r.read(MOST + 1)
    except OSError:
        raise ValueError("This computer cannot reach Telegram. The network may block it; a VPN on this computer helps.") from None
    if len(b) > MOST:
        raise ValueError("That file is too large.")
    return b


def hear(m):
    """One message. Only the paired person is answered; to anyone else the bot is silent."""
    chat, text = m["chat"], (m.get("text") or "").strip()
    who = kept().get("owner")
    if who is None:
        c = _run["code"]
        if c and chat.get("type") == "private" and hmac.compare_digest(text.encode(), f"/start {c}".encode()):
            _run["code"] = None
            keep(owner=chat["id"], lang="ar" if (m.get("from", {}).get("language_code") or "").startswith("ar") else "en")
            send(say("paired"))
            send_link()
        return
    if chat["id"] != who:
        return
    doc = m.get("document") or (max(m["photo"], key=lambda p: p.get("file_size", 0)) if m.get("photo") else None)
    if not doc:
        return send_link() if text.split("@")[0] in ("/link", "/start") else send(say("help"))
    cap = re.sub(r"\s+", " ", m.get("caption") or "").strip()
    name = cap or (doc.get("file_name") or time.strftime("telegram_%Y%m%d_%H%M%S") + ".jpg")
    if doc.get("file_size", 0) > MOST:
        return send(say("big"))
    try:
        j = _hands["receive"](name + ".file" if cap else name, fetch(doc["file_id"]))
    except ValueError as e:
        return send(say("failed", name, e))
    got = send(say("added", name, j["total"], 0), reply_to_message_id=m["message_id"])
    _run["watch"].append(dict(id=j["id"], name=name, msg=got["message_id"], said=0))


def report():
    """Moves the percentages on, and says when a file has been read."""
    jobs = {j["id"]: j for j in _hands["show"]()}
    for w in list(_run["watch"]):
        j = jobs.get(w["id"])
        if not j or j["state"] in ("done", "failed", "stopped"):
            _run["watch"].remove(w)
        if not j:
            continue
        if j["state"] == "done":
            read = "\n".join(_hands["lines"](j["first"])[:8]) if j["first"] and j["total"] == 1 else ""
            text = "\n\n".join(x for x in (say("done", w["name"], j["total"]), read, address(j["first"]) if j["first"] else "") if x)
        elif j["state"] == "failed":
            text = say("failed", w["name"], j["error"] or "")
        elif j["percent"] >= w["said"] + 5:
            w["said"], text = j["percent"], say("added", w["name"], j["total"], j["percent"])
        else:
            continue
        call("editMessageText", chat_id=kept()["owner"], message_id=w["msg"], text=text[:4000], link_preview_options=dict(is_disabled=True))


def listen(gen):
    pause = 2
    while gen == _run["gen"]:
        try:
            busy = bool(_run["watch"])
            if busy:
                report()
            got = call("getUpdates", wait=70, offset=kept().get("offset", 0), timeout=4 if busy else 40, allowed_updates=["message"])
            now["bot"], pause = None, 2
            for u in got:
                if gen != _run["gen"]:
                    return
                keep(offset=u["update_id"] + 1)                       # first, so that a file that brings the app down is not tried for ever
                if u.get("message"):
                    try:
                        hear(u["message"])
                    except (ValueError, KeyError, TypeError) as e:
                        print("telegram:", e, flush=True)
        except ValueError as e:
            now["bot"] = str(e)
            time.sleep(pause)
            pause = min(120, pause * 2)
        except Exception as e:                                      # the bot must not die of one odd thing
            print("telegram:", type(e).__name__, flush=True)
            time.sleep(pause)


# ---------------------------------------------------------------- the tunnel
def program():
    return shutil.which("cloudflared") or next((p for p in (str(ROOT / "tools/cloudflared.exe"), *(rf"{os.environ.get(v, '')}\cloudflared\cloudflared.exe" for v in ("ProgramFiles(x86)", "ProgramFiles"))) if os.path.exists(p)), None)


def _tie(p):
    """The tunnel ends with the app, however the app ends"""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    if not _run.get("job"):
        _run["job"] = k.CreateJobObjectW(None, None)
        info = (ctypes.c_ubyte * 144)()                             # JOBOBJECT_EXTENDED_LIMIT_INFORMATION; LimitFlags is at byte 16
        ctypes.c_uint32.from_buffer(info, 16).value = 0x2000        # kill when the last handle closes
        k.SetInformationJobObject(wintypes.HANDLE(_run["job"]), 9, info, 144)
    k.AssignProcessToJobObject(wintypes.HANDLE(_run["job"]), wintypes.HANDLE(int(p._handle)))


def tunnel(gen):
    pause = 10
    while gen == _run["gen"]:
        now.update(state="starting", url=None, key=None)
        conf = ROOT / "data/tunnel.yml"                             # an empty one: a tunnel set up for something else must not get in the way
        conf.write_text("")
        p = subprocess.Popen([program(), "tunnel", "--config", str(conf), "--no-autoupdate", "--url", f"http://127.0.0.1:{DOOR}"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=QUIET)
        _run["proc"] = p
        _tie(p)
        if gen != _run["gen"]:
            p.kill()
        late = threading.Timer(75, lambda: now["key"] or p.kill())   # now and then it hangs without a link and without a word
        late.daemon = True
        late.start()
        url = None
        for l in p.stderr:
            m = re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", l)
            url = m.group() if m else url
            if url and "Registered tunnel connection" in l and not now["key"] and gen == _run["gen"]:
                now.update(key=secrets.token_urlsafe(32), state="checking")
                threading.Thread(target=_prove, args=(gen, p, url), daemon=True).start()
        p.wait()
        late.cancel()
        if gen == _run["gen"]:
            if now["url"]:
                pause = 10
            now.update(state="waiting", url=None, key=None, error="The link was cut off. A new one is being made." if now["url"] else
                       "Cloudflare gave a link that does not work. The app keeps trying and sends the link when one works.")
            time.sleep(pause)
            pause = min(180, pause * 2)


def known(host):
    """Does the world know this address yet? Asked over https, so that this computer does not remember a too early no."""
    q = urllib.request.Request(f"https://cloudflare-dns.com/dns-query?name={host}&type=A", headers={"accept": "application/dns-json", "User-Agent": "curl/8"})
    try:
        with urllib.request.urlopen(q, timeout=10) as r:
            return bool(json.load(r).get("Answer"))
    except (OSError, ValueError):
        return False


def _prove(gen, p, url, step=20, tries=9):
    """A link counts only once its address is really there; one that stays dead is thrown away."""
    for _ in range(tries):
        time.sleep(step)
        if gen != _run["gen"] or p.poll() is not None:
            return
        if known(url[8:]):
            now.update(url=url, state="on", error=None)
            return _tell(gen)
    p.kill()


def _tell(gen):
    url = now["url"]

    def bring(how):                                                   # Telegram may be out of reach for hours; the link waits for it
        while gen == _run["gen"] and url and now["url"] == url:
            try:
                return how()
            except ValueError as e:
                if "webhook" in str(e):                               # deleted in Discord: no use in knocking on
                    return print("discord:", e, flush=True)
                time.sleep(30)
    if kept().get("hook"):
        threading.Thread(target=bring, args=(lambda: discord(link_text()),), daemon=True).start()
    if kept().get("owner") and token():
        bring(send_link)


# ---------------------------------------------------------------- on, off, and who may come in
def own_key():
    """On a rented machine the address stays the same, so the key does too. Delete data/cloud.key for a new one."""
    f = ROOT / "data/cloud.key"
    if not f.exists():
        with open(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as h:
            h.write(secrets.token_urlsafe(32))
    k = f.read_text().strip()
    if len(k) < 32:
        raise SystemExit("data/cloud.key is too short. Delete it and start again.")
    return k


def restart():
    with _lock:
        _run["gen"] += 1
        g, p = _run["gen"], _run["proc"]
        _run["proc"] = None
        if p and p.poll() is None:
            p.kill()
        now.update(url=None, key=None, state="off", error=None, bot=None)
        if CLOUD:
            return now.update(url=CLOUD.rstrip("/"), key=own_key(), state="on")
        if not kept().get("on"):
            return
        if program():
            threading.Thread(target=tunnel, args=(g,), daemon=True).start()
        else:
            now.update(state="missing")
        if kept().get("token"):
            threading.Thread(target=listen, args=(g,), daemon=True).start()


def switch(on):
    keep(on=bool(on))
    restart()


def forget():
    keep(token=None, bot=None, owner=None, offset=None)
    _run["watch"].clear()
    restart()


def state():
    d = kept()
    if d.get("bot") and d.get("owner") is None and not _run["code"]:
        _run["code"] = secrets.token_urlsafe(16)
    return dict(discord=bool(d.get("hook")), on=bool(d.get("on")), state=now["state"], error=now["error"], link=address(), bot=d.get("bot"), paired=d.get("owner") is not None, trouble=now["bot"],
                pair=f"https://t.me/{d['bot']}?start={_run['code']}" if d.get("bot") and d.get("owner") is None else None)


def used(every=20):
    """On a rented machine: somebody is using the reader. An hour without this and the machine stops itself (cloud/idle.sh)."""
    if CLOUD and time.time() - _run.get("used", 0) > every:
        _run["used"] = time.time()
        try:
            (ROOT / "runs").mkdir(exist_ok=True)
            (ROOT / "runs/used").touch()
        except OSError as e:
            print("used:", e, flush=True)


def busy():
    """Files that are still being read count as use, with nobody watching."""
    while True:
        try:
            if any(j["state"] not in ("done", "failed", "stopped") for j in _hands["show"]()):
                used()
        except Exception as e:                                      # the count goes on whatever one look runs into
            print("busy:", e, flush=True)
        time.sleep(60)


CLOSED = ("/api/share", "/api/name", "/api/start", "/api/stopjob", "/api/night", "/api/way")      # settings are changed at the computer itself


def admit(path, host, origin, cookie):
    """-> "in", "enter" (came with the whole link: gets the cookie) or "no" """
    if not now["url"] or not now["key"] or not CLOUD and host != urllib.parse.urlparse(now["url"]).netloc:   # RunPod may hand on another name; the key decides
        return "no"
    if origin and origin != now["url"]:
        return "no"
    key, path = now["key"].encode(), urllib.parse.urlparse(path).path
    if path.startswith("/k/"):
        return "enter" if hmac.compare_digest(path[3:].encode(), key) else "no"
    if path.startswith(CLOSED):
        return "no"
    got = dict(c.strip().split("=", 1) for c in (cookie or "").split(";") if "=" in c).get("mr", "")
    return "in" if hmac.compare_digest(got.encode(), key) else "no"

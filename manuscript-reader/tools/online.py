"""The reader on a rented machine (Runpod), on and off from this PC. The link goes to Discord.
python tools/online.py on       rents the cheapest free card, waits until the reader is awake, sends the link
python tools/online.py off      keeps what was changed online, then gives the machine back
python tools/online.py state    says whether it is on
python tools/online.py key      another Runpod key
The Runpod key is pasted once, locked with the Windows account, and goes to Runpod only.
"""
import base64
import getpass
import json
import re
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reader import outside  # noqa: E402

FILE = ROOT / "data/online.json"
API = "https://api.runpod.io/v2"
NAME = "moon-online"                                                 # the same name as mooon.site/man uses; no other machine is touched
MOST, TOP = 0.57, 1.0                                                # dollars an hour: taken without asking; and the most that is even offered
IMAGE = "runpod/pytorch:3.1.1-cu1281-torch280-ubuntu2404"
WAKE = 'bash -c "[ -f /store/wake.sh ] && bash /store/wake.sh > /root/wake.log 2>&1 & exec /start.sh"'
STORAGE = "moon-reader"                                              # the shared storage's name at Runpod


class Said(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def ask(path, body=None, how=None, key=None):
    q = urllib.request.Request(API + path, json.dumps(body).encode() if body is not None else None, method=how or ("POST" if body is not None else "GET"),
                               headers={"Authorization": f"Bearer {key or runpod_key()}", "Content-Type": "application/json", "User-Agent": "curl/8"})
    try:
        with urllib.request.urlopen(q, timeout=40) as r:
            t = r.read()
            return json.loads(t) if t.strip() else {}
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read())
        except ValueError:
            d = {}
        raise Said(e.code, str(d.get("detail") or d.get("title") or f"Runpod answered {e.code}")[:200]) from None
    except OSError:
        raise Said(0, "This computer cannot reach Runpod right now.") from None


def runpod_key(new=False):
    try:
        if not new:
            return outside._dpapi(base64.b64decode(json.loads(FILE.read_text())["key"]), False).decode()
    except (OSError, ValueError, KeyError):
        pass
    print("Once only: your Runpod key.\nOpen https://console.runpod.io/user/credentials , press Create API key, choose All, and copy it.\n")
    while True:
        k = getpass.getpass("Paste the key here and press Enter (it stays invisible): ").strip()
        if not k:
            raise SystemExit("Nothing was changed.")
        try:
            ask("/pods", key=k)
        except Said as e:
            print("Runpod does not accept this key. Copy it again." if e.code in (401, 403) else e)
            continue
        FILE.write_text(json.dumps(dict(key=base64.b64encode(outside._dpapi(k.encode(), True)).decode())))
        print("The key is saved.\n")
        return k


def tell(text):
    try:
        if not outside.discord(text):
            print("(Discord is not connected.)")
    except ValueError as e:
        print(e)


def mine():
    return [p for p in ask("/pods").get("pods") or [] if p.get("name") == NAME and re.fullmatch("[a-z0-9]+", p["id"]) and p.get("status") != "TERMINATED"]


def inside(pod, line, wait=20):
    """One line of shell on the machine -> what it printed, or None while the machine is not ready"""
    try:
        d = ask(f"/pods/{pod}/exec", dict(command=["bash", "-c", line], timeoutSeconds=wait))
    except Said as e:
        if e.code in (0, 409, 429, 502, 503, 504):
            return None
        raise
    return (d.get("stdout") or "").strip() if d.get("exitCode") == 0 else None


def awake(link):
    try:
        urllib.request.build_opener(Stay).open(urllib.request.Request(link, headers={"User-Agent": "curl/8"}), timeout=10).close()
    except urllib.error.HTTPError as e:
        return e.code == 303
    except OSError:
        pass
    return False


def link_of(pod):
    k = inside(pod, "cat /workspace/moon/data/cloud.key")
    k = k if k and re.fullmatch(r"[\w-]{32,}", k) else None
    link = k and f"https://{pod}-8791.proxy.runpod.net/k/{k}"
    return link if link and awake(link) else None


def cards(top):
    g = ask("/catalog/gpus?include=AVAILABILITY&product=POD&cloud=SECURE&minCudaVersion=12.8").get("gpus") or []
    price = lambda x: (x.get("price") or {}).get("secure")
    return sorted(((price(x), x["id"]) for x in g if x["id"].startswith("NVIDIA") and x.get("memory", 0) >= 16 and price(x) and price(x) <= top and x.get("availability") not in (None, "", "NONE")))


def rent():
    store = next((v["id"] for v in ask("/global-volumes").get("globalVolumes") or [] if v["name"] == STORAGE), None)
    if not store:
        print("The shared storage is not in this Runpod account.")
        return None
    L = cards(TOP)
    good, dear = [x for x in L if x[0] <= MOST], [x for x in L if x[0] > MOST]
    if not good:
        if not dear:
            print(f"Every card up to ${TOP:.2f} an hour is taken. Nothing was rented. Try again in a while.")
            return None
        print(f"Every card up to ${MOST:.2f} an hour is taken. The cheapest free one is {dear[0][1]} at ${dear[0][0]:.2f} an hour.")
        if input("Take it? Type yes or no: ").strip().lower() not in ("y", "yes"):
            print("Nothing was rented.")
            return None
        good = [x for x in dear if x[0] <= dear[0][0]]
    for cost, gpu in good:
        try:
            p = ask("/pods", dict(name=NAME, image=IMAGE, args=WAKE, cloud="SECURE", disk=50, ports=["8791/http"], gpu=dict(id=gpu, count=1, minCudaVersion="12.8"),
                                  mounts={"global": [dict(volumeId=store, path="/store")]}))
            print(f"Rented: {gpu}, ${cost:.2f} an hour. It costs money from now on.")
            return p.get("id") or True
        except Said as e:
            if e.code != 400:                                        # 400: the card went to somebody else a moment ago
                raise
    print("The free cards were taken a moment ago. Nothing was rented. Try again.")
    return None


def on(most=20 * 60, step=10):
    got = mine()
    if not got and not rent():
        return False
    print("It wakes up. This takes about 5 minutes; keep this window open.")
    end = time.time() + most
    while time.time() < end:
        for p in mine():
            link = link_of(p["id"])
            if link:
                tell(f"The online reader is ON. It turns itself off after an hour without use.\nالقارئ على الإنترنت يعمل الآن، ويتوقف وحده بعد ساعة بلا استعمال.\n{link}")
                print("\nIt is ON. The link is in Discord and opens now.")
                webbrowser.open(link)
                return True
        print(".", end="", flush=True)
        time.sleep(step)
    print("\nIt did not wake up in time and STILL COSTS MONEY. Open 'Online OFF' to give it back.")
    tell("The online reader did not wake up and still costs money. Open 'Online OFF' on the PC.")
    return False


def off(tries=80, step=6):
    """The machine keeps what was changed, then gives itself back (cloud/idle.sh); closing this window does not stop that"""
    L = mine()
    if not L:
        print("It is already OFF. Nothing costs money by the hour.")
        return True
    for p in L:
        if inside(p["id"], "f=/workspace/moon/idle.sh; [ -f $f ] && { nohup bash $f 1 >> /workspace/moon/runs/idle.log 2>&1 < /dev/null & echo stopping; }") != "stopping":
            print("It is not ready to be told yet. Try again in a minute. It is still ON and costs money.")
            return False
    print("It keeps what was changed online, then turns itself off.")
    for _ in range(tries):
        if not mine():
            print("\nIt is OFF.")
            tell("The online reader is OFF.\nالقارئ على الإنترنت متوقف.")
            return True
        print(".", end="", flush=True)
        time.sleep(step)
    print("\nIt is still on. Look at https://console.runpod.io/pods")
    return False


def main():
    do = (sys.argv[1:] or ["state"])[0]
    if do == "key":
        return runpod_key(True)
    if do in ("on", "off"):
        return dict(on=on, off=off)[do]()
    print("It is ON." if any(link_of(p["id"]) for p in mine()) else "A machine is rented and not awake yet." if mine() else "It is OFF.")


if __name__ == "__main__":
    try:
        main()
    except Said as e:
        print(f"\n{e}\nLook at https://console.runpod.io/pods to see whether a machine is on.")
    except (KeyboardInterrupt, EOFError):
        print("\nStopped here. If a machine was rented it is still on: open 'Online OFF'.")

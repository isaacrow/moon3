"""What opens together with the reader on this computer: the PDF library (without its scanning), its door for Moon, and Moon
itself, which also gets a web link that is sent to Discord. Started by at_start.py when data/together.json says what there is:
    {"moon": "D:/moon-here", "run": [{"name": "library", "port": 8086, "cwd": "D:/pdf-library", "do": ["python.exe", "quiet.py", "..."]}],
     "tell": ["D:/pdf-library/trial.txt"]}
Whatever is open already is left alone. What it says goes to runs/together.log.
"""
import json
import mimetypes
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MOON = 5199
LINK = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
mimetypes.add_type("text/javascript", ".js")                        # Windows may say something else
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("text/turtle", ".ttl")


def say(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def busy(port):
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(("127.0.0.1", port)) == 0


def keep_open(name, port, cwd, do):
    """Opens a program and opens it again when it closes; one that somebody else opened is left alone"""
    rest = 5
    while True:
        if busy(port):
            time.sleep(20)
            continue
        t = time.time()
        with open(ROOT / f"runs/{name}.log", "w", encoding="utf-8") as f:
            say("opening", name)
            subprocess.run(do, cwd=cwd, stdin=subprocess.DEVNULL, stdout=f, stderr=f, creationflags=subprocess.CREATE_NO_WINDOW,
                           env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "OMP_NUM_THREADS": "3"})
        rest = 5 if time.time() - t > 600 else min(300, rest * 2)
        say(name, "closed; again in", rest, "s")
        time.sleep(rest)


def file_of(site, path):
    """The file behind an address of Moon, as its host serves it; None when there is none"""
    u = urllib.parse.unquote(path.split("?")[0].split("#")[0])
    f = (site / u.lstrip("/")).resolve()
    if "\0" in u or not f.is_relative_to(site):
        return None
    if u == "/":
        f = site / "index.html"
    elif u == "/opac":
        f = site / "opac.html"
    if f.is_file():
        return f
    return None if re.search(r"\.\w+$", u) else site / "moon/index.html"      # Moon's own screens are one page


def moon(site):
    site = Path(site).resolve()

    class Moon(BaseHTTPRequestHandler):
        server_version, sys_version = "Moon", ""
        timeout = 60

        def do_GET(self):
            try:
                f = file_of(site, self.path)
            except (OSError, ValueError):
                f = None
            if self.path == "/robots.txt" or not f:
                b, code, kind = (b"User-agent: *\nDisallow: /\n", 200, "text/plain") if f or self.path == "/robots.txt" else (b"", 404, "text/plain")
            else:
                b, code, kind = f.read_bytes(), 200, mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            self.send_response(code)
            for k, v in (("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text/") else "")), ("Content-Length", str(len(b))), ("X-Robots-Tag", "noindex"),
                         ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "max-age=86400" if "/assets/" in self.path else "no-cache")):
                self.send_header(k, v)
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(b)

        do_HEAD = do_GET

        def log_message(self, *a):
            pass

    while True:
        try:
            ThreadingHTTPServer(("127.0.0.1", MOON), Moon).serve_forever()
        except OSError:
            time.sleep(20)                                           # somebody else has the door; ours when it is free


def link(tell):
    """Moon's own web link: made, proved, let in by the two programs, and sent to Discord"""
    from reader import outside as o
    conf, pause = ROOT / "data/tunnel.yml", 10
    while True:
        conf.write_text("")
        p = subprocess.Popen([o.program(), "tunnel", "--config", str(conf), "--no-autoupdate", "--url", f"http://127.0.0.1:{MOON}"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        o._tie(p)
        got, t = {}, time.time()

        def prove(url):
            for _ in range(20):
                time.sleep(20)
                if p.poll() is not None:
                    return
                if o.known(url[8:]):
                    for f in tell:
                        try:
                            old = Path(f).read_text(encoding="utf-8").split()
                        except OSError:
                            old = []
                        Path(f).write_text("\n".join([url] + [a for a in old if a != url][:1]) + "\n", encoding="utf-8")
                    say("Moon's link is on")
                    try:
                        o.discord(f"Moon, with the manuscripts and the books. Open it in Chrome on this PC; sign in once.\nمون، ومعه المخطوطات والكتب. افتحه في كروم على هذا الحاسوب، وسجّل الدخول مرة واحدة.\n{url}/dashboard/")
                    except ValueError as e:
                        say(e)
                    return
            p.kill()
        late = threading.Timer(75, lambda: got or p.kill())
        late.daemon = True
        late.start()
        url = None
        for l in p.stderr:
            m = LINK.search(l)
            url = m.group() if m else url
            if url and "Registered tunnel connection" in l and not got:
                got["url"] = url
                threading.Thread(target=prove, args=(url,), daemon=True).start()
        p.wait()
        late.cancel()
        pause = 10 if time.time() - t > 600 else min(300, pause * 2)
        say("Moon's link was cut off; a new one in", pause, "s")
        time.sleep(pause)


def main():
    try:
        only = socket.socket()                                       # one of these at a time
        only.bind(("127.0.0.1", 8798))
    except OSError:
        return
    c = json.loads((ROOT / "data/together.json").read_text(encoding="utf-8"))
    for r in c.get("run", []):
        threading.Thread(target=keep_open, args=(r["name"], r["port"], r["cwd"], r["do"]), daemon=True).start()
    if c.get("moon"):
        threading.Thread(target=moon, args=(c["moon"],), daemon=True).start()
        threading.Thread(target=link, args=([str(ROOT / "data/moon-trial.txt")] + c.get("tell", []),), daemon=True).start()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()

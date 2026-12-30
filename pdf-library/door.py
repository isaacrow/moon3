"""The door between Moon (mooon.site) and the PDF library on this computer.     python door.py

The library (Alqami, port 8086) is a project of its own and stays as it is. This small program, on port 8087, lets Moon's
own search do two things with it: search the words of its books, and look at a page. Nothing here can scan, clear, upload or
change a setting, no other website is answered, and folder names on this computer are never told. (The library's own screen
opens whole inside Moon and does not need this door.)
Needs Python 3.9 or later and nothing else. Works on Windows and Linux.
"""
import http.client
import json
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = 1                                                          # raised when Moon needs something new from this door
SITES = {"https://mooon.site", "https://www.mooon.site"}
HERE = ("localhost", "127.0.0.1")
PORT = int(os.environ.get("LIBRARY_DOOR_PORT", 8087))
LIBRARY = ("127.0.0.1", int(os.environ.get("LIBRARY_PORT", 8086)))


class Away(Exception):
    pass


def ask(path, body=None, wait=60):
    """One request to the library -> the open response"""
    c = http.client.HTTPConnection(*LIBRARY, timeout=wait)
    try:
        c.request("POST" if body is not None else "GET", path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
        r = c.getresponse()
    except OSError:
        c.close()
        raise Away("The library is not running.")
    r.whole = c                                                      # keeps the connection for as long as the answer is read
    return r


def answer(path, body=None, wait=60):
    r = ask(path, body, wait)
    try:
        d = json.loads(r.read())
    except (OSError, ValueError, http.client.HTTPException):
        raise Away("The library did not answer.")
    finally:
        r.whole.close()
    return d


# ---------------------------------------------------------------- the books
_kept, _lock = dict(at=0., data=None), threading.Lock()


def state():
    """The library's list of books, asked for at most every 20 seconds"""
    with _lock:
        if _kept["data"] is None or time.time() - _kept["at"] > 20:
            d = answer("/api/documents_status")
            files = [dict(file=f["name"], category=f.get("category") or "books", mb=f.get("size_mb") or 0, read=bool(f.get("indexed"))) for f in d.get("all_files", [])]
            _kept.update(at=time.time(), data=dict(files=files, names={f["file"] for f in files}, scanning=bool((d.get("scan_state") or {}).get("is_scanning")),
                         categories=[dict(id=c["id"], ar=c["name_ar"], en=c["name_en"], count=c.get("count", 0)) for c in d.get("categories", [])]))
        return _kept["data"]


def title(file):
    """A file name as a title: without its ending, its underscores and the number in front"""
    t = re.sub(r"\.(pdf|png|jpe?g|webp)$", "", file, flags=re.I)
    t = re.sub(r"\s+", " ", re.sub(r"[_]+", " ", t)).strip()
    return re.sub(r"^\d+\s*[-.)–]\s*(?=\D)", "", t).strip(" -.") or file


def category_of(c):
    """A kind of material the library knows, or None for all"""
    return c if any(c == k["id"] for k in state()["categories"]) else None


def place(s):
    """Where a passage stands -> the parts Moon needs, without the library's inner data"""
    B = s.get("bboxes") or []
    if isinstance(B, str):
        try:
            B = json.loads(B)
        except ValueError:
            B = []
    f = s.get("file_name") or ""
    return dict(file=f, title=title(f), page=int(s.get("page_num") or 1), start=s.get("start_line"), end=s.get("end_line"), category=s.get("category") or "books",
                boxes=boxes(B), text=re.sub(r"\s+", " ", str(s.get("text") or "")).strip()[:600])


def boxes(B):
    return [[float(x) for x in b] for b in B if isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(x, (int, float)) for x in b)][:80] if isinstance(B, list) else []


def find(q, category="", limit=24):
    d = answer("/api/search_words", dict(query=q, limit=limit, category=category_of(category)))
    if not d.get("success"):
        raise ValueError("The library could not search.")
    return dict(hits=[dict(place(r), exact=bool(r.get("exact_match"))) for r in d.get("results", [])])


def page(file, n, B=(), start=None, end=None):
    if file not in state()["names"]:                                 # only a book of the library, never another file of this computer
        raise ValueError("The library has no such book.")
    num = lambda v: v if isinstance(v, int) else None
    d = answer("/api/render_highlight", dict(file_name=file, page_num=max(1, int(n)), bboxes=boxes(list(B)), start_line=num(start), end_line=num(end)), 120)
    if not d.get("success"):
        raise ValueError("This page could not be opened. The book may have fewer pages.")
    kind = next(f["category"] for f in state()["files"] if f["file"] == file)
    return dict(file=file, title=title(file), category=kind, page=max(1, int(n)), image=d["image_data"], text=d.get("page_text") or "", marked=d.get("highlighted_text") or "",
                lines=[dict(n=l.get("line_no"), text=l["text"]) for l in d.get("lines", [])])


# ---------------------------------------------------------------- who may ask
def trial():
    """Moon's own copy on this computer also has a web link, which changes: one address a line in trial.txt; usually none"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "trial.txt"), encoding="utf-8") as f:
            return [a for a in f.read().split() if re.fullmatch(r"https://[a-z0-9-]+\.trycloudflare\.com", a)]
    except OSError:
        return []


def may(host, origin):
    """Only a page of Moon, or one opened on this computer, and only by this computer's own name (a borrowed name is a trick)"""
    if urllib.parse.urlparse("//" + (host or "")).hostname not in HERE:
        return False
    return not origin or origin in SITES or urllib.parse.urlparse(origin).hostname in HERE or origin in trial()


class Door(BaseHTTPRequestHandler):
    server_version, sys_version = "Library", ""

    def log_message(self, *a):
        pass

    def head(self, code, kind="application/json; charset=utf-8", more=()):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        o = self.headers.get("Origin")
        if o and may(self.headers.get("Host"), o):
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
        for k, v in more:
            self.send_header(k, v)

    def give(self, d, code=200):
        b = json.dumps(d, ensure_ascii=False).encode()
        self.head(code, more=[("Content-Length", str(len(b)))])
        self.end_headers()
        self.wfile.write(b)

    def allowed(self):
        if may(self.headers.get("Host"), self.headers.get("Origin")):
            return True
        self.give(dict(error="Not allowed"), 403)
        return False

    def do_OPTIONS(self):
        ok = self.headers.get("Origin") and may(self.headers.get("Host"), self.headers.get("Origin"))
        self.head(204 if ok else 403, more=[("Access-Control-Allow-Methods", "GET, POST"), ("Access-Control-Allow-Headers", "Content-Type"),
                                            ("Access-Control-Allow-Private-Network", "true"), ("Access-Control-Allow-Local-Network", "true")] if ok else ())
        self.end_headers()

    def run(self, f):
        try:
            f()
        except Away as e:
            self.give(dict(error=str(e), away=True), 503)
        except (ValueError, KeyError, TypeError) as e:
            self.give(dict(error=str(e) if isinstance(e, ValueError) and str(e).startswith("Th") else "Something in the request is missing or wrong."), 400)
        except ConnectionError:
            pass                                                     # the page was closed

    def do_GET(self):
        if not self.allowed():
            return
        u = urllib.parse.urlparse(self.path)

        def hello():
            try:
                d = state()
                self.give(dict(version=VERSION, running=True, books=len(d["files"]), read=sum(f["read"] for f in d["files"]), scanning=d["scanning"], categories=d["categories"]))
            except Away:                                             # the door is here, the library behind it is not started
                self.give(dict(version=VERSION, running=False, books=0, read=0, scanning=False, categories=[]))
        way = {"/moon/hello": hello}.get(u.path)
        self.run(way) if way else self.give(dict(error="No such address"), 404)

    def do_POST(self):
        if not self.allowed():
            return
        size = int(self.headers.get("Content-Length") or 0)
        if size > 200_000:
            self.close_connection = True
            return self.give(dict(error="Too long"), 413)
        raw, path = self.rfile.read(size), urllib.parse.urlparse(self.path).path

        def work():
            d = json.loads(raw or b"{}")
            if path == "/moon/find":
                q = str(d["q"]).strip()[:300]
                return self.give(find(q, d.get("category") or "") if q else dict(hits=[]))
            self.give(page(str(d["file"]), d.get("page", 1), d.get("boxes") or (), d.get("start"), d.get("end")))
        self.run(work) if path in ("/moon/find", "/moon/page") else self.give(dict(error="No such address"), 404)

def main():
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = os.name != "nt"        # on Windows it would let a second door open beside the first
    try:
        s = ThreadingHTTPServer(("127.0.0.1", PORT), Door)
    except OSError:
        return print("The door is already open.")
    print(f"The library's door for Moon is open: http://localhost:{PORT}/moon/hello")
    s.serve_forever()


if __name__ == "__main__":
    main()

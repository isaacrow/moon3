"""python test_door.py     A small stand-in plays the library, so nothing of the real one is touched."""
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import door

ASKED, FILES = [], ["12 - كتاب_الأم.pdf", "Lenin.pdf", "صورة.jpg"]
SRC = dict(file_name=FILES[0], page_num=7, start_line=2, end_line=4, category="books", bboxes="[[1,2,3,4]]", text="قال  الشافعي", full_path="C:/secret", metadata=dict(x=1))


class Library(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, d, raw=False):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(d if raw else json.dumps(d).encode())

    def do_GET(self):
        ASKED.append(self.path)
        self.out(dict(all_files=[dict(name=f, full_path="C:/secret/" + f, category="maps" if i == 2 else "books", size_mb=1.5, indexed=i != 1) for i, f in enumerate(FILES)],
                      categories=[dict(id="books", name_ar="كتب", name_en="Books", count=2), dict(id="maps", name_ar="خرائط", name_en="Maps", count=1)], scan_state={}, documents_path="C:/secret"))

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ASKED.append((self.path, d))
        if self.path == "/api/search_words":
            self.out(dict(success=True, results=[dict(SRC, exact_match=True)]))
        elif self.path == "/api/render_highlight":
            self.out(dict(success=True, image_data="data:image/jpeg;base64,AA", page_text="نص", highlighted_text="نص", lines=[dict(line_no=1, text="نص", bbox=[1, 2, 3, 4])]) if d["page_num"] < 90 else dict(success=False, error="C:/secret"))


def start(cls, port=0):
    s = ThreadingHTTPServer(("127.0.0.1", port), cls)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


lib, d = start(Library), start(door.Door)
door.LIBRARY = lib.server_address


def call(path, body=None, origin="https://mooon.site", host=None, method=None):
    c = http.client.HTTPConnection(*d.server_address, timeout=10)
    h = {"Host": host or f"localhost:{d.server_address[1]}", **({"Origin": origin} if origin else {})}
    c.request(method or ("POST" if body is not None else "GET"), path, json.dumps(body).encode() if body is not None else None, h)
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read().decode()


def test_moon_alone():
    s, h, b = call("/moon/hello")
    assert s == 200 and h["Access-Control-Allow-Origin"] == "https://mooon.site" and json.loads(b)["books"] == 3 and json.loads(b)["read"] == 2
    for o in ("https://evil.example", "https://mooon.site.evil.example", "http://mooon.site", "null"):
        s, h, b = call("/moon/hello", origin=o)
        assert s == 403 and "Access-Control-Allow-Origin" not in h, o
    assert call("/moon/hello", host="evil.example")[0] == 403                     # a name made to point at this computer
    assert call("/moon/find", method="OPTIONS")[0] == 204 and call("/moon/find", method="OPTIONS", origin="https://evil.example")[0] == 403


def test_nothing_else_opens():
    n = len(ASKED)
    for p in ("/api/clear", "/api/scan_all", "/api/query_stream", "/moon/clear", "/", "/moon/../api/clear"):
        assert call(p, {})[0] == 404, p
    for p in ("/", "/api/documents_status"):
        assert call(p)[0] == 404, p
    assert len(ASKED) == n


def test_search_and_page():
    s, _, b = call("/moon/find", dict(q="الشافعي", category="no such"))
    h = json.loads(b)["hits"][0]
    assert h["page"] == 7 and h["boxes"] == [[1, 2, 3, 4]] and h["text"] == "قال الشافعي" and h["exact"] and ASKED[-1][1]["category"] is None
    assert json.loads(call("/moon/page", dict(file=FILES[2], page=1))[2])["category"] == "maps"
    assert json.loads(call("/moon/page", dict(file=FILES[0], page=7, boxes=[[1, 2, 3, 4], "x"], start=2, end=4))[2])["lines"] == [dict(n=1, text="نص")]
    n = len(ASKED)
    for f in ("../../secrets.pdf", "C:/Windows/win.ini", ""):
        assert call("/moon/page", dict(file=f, page=1))[0] == 400
    assert not any(isinstance(a, tuple) and a[0] == "/api/render_highlight" for a in ASKED[n:])
    s, _, b = call("/moon/page", dict(file=FILES[0], page=99))
    assert s == 400 and "secret" not in b
    assert call("/moon/find", dict())[0] == 400 and call("/moon/find", dict(q=" "))[2] == '{"hits": []}'


def test_folders_are_never_told():
    for p, b in (("/moon/hello", None), ("/moon/find", dict(q="x y")), ("/moon/page", dict(file=FILES[0], page=2))):
        assert "secret" not in call(p, b)[2], p


def test_library_off():
    keep = door.LIBRARY
    door.LIBRARY, door._kept["data"] = ("127.0.0.1", 9), None
    try:
        s, _, b = call("/moon/hello")
        assert s == 200 and json.loads(b)["running"] is False
        assert call("/moon/find", dict(q="abc"))[0] == 503 and call("/moon/page", dict(file="a", page=1))[0] == 503
    finally:
        door.LIBRARY = keep


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok ", k)

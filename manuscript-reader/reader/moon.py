"""The door for Moon (mooon.site, the moon3 repository): what its screens may ask the reader on this computer.

Only the addresses under /moon/ answer Moon, and only when the page asking is Moon itself; everything else stays closed to
other websites. Moon reads, asks and hands over a photo to be read. It cannot correct, teach, delete or change a setting.
"""
import json
import re
import sys

VERSION = 1                                                          # raised when Moon needs something new from the reader
SITES = {"https://mooon.site", "https://www.mooon.site"}


def trial():
    """The addresses of Moon's own copy on this computer (tools/together.py), one a line in data/moon-trial.txt -> with a space between; usually none"""
    from . import ROOT
    try:
        a = (ROOT / "data/moon-trial.txt").read_text(encoding="utf-8").split()
    except OSError:
        return ""
    return " ".join(x for x in a if re.fullmatch(r"https://[a-z0-9-]+\.trycloudflare\.com", x))


def here(origin):
    """Moon's own copy on this computer, where tools/together.py is set up to open one"""
    from . import ROOT
    return origin == "http://localhost:5199" and (ROOT / "data/together.json").exists()


def _server():
    """The server that is running: started as a program it is __main__, and importing it again would load everything twice"""
    m = sys.modules.get("__main__")
    if hasattr(m, "CAT"):
        return m
    from . import server
    return server


def may(origin, path):
    return (origin in SITES or bool(origin) and (here(origin) or origin in trial().split())) and path.split("?")[0].startswith("/moon/")


def outside_links(f):
    from . import authority, bibframe
    S = f.get("subfields") or []
    if any(k in "01" for k, _ in S):
        return []
    one = lambda k: bibframe.tidy(bibframe.one(S, k))
    if f["tag"] in ("100", "700", "600") and one("a") and not one("t"):
        same = authority.person(one("a"), one("d"))[1]
        return [["0", u] for u in same if "id.loc.gov" in u] + [["1", u] for u in same if "wikidata" in u]
    if f["tag"] == "650":
        L = [bibframe.tidy(v).rstrip(". ") for k, v in S if k in "avxyz" and bibframe.tidy(v)]
        near, u = authority.subject(L)[1:3] if L else (None, None)
        return [["0", u]] if near == "=" else []                      # only the very same heading; a wider one would say too much
    return []


def record(key):
    """The catalogue record with its MARC fields, as Moon's own MARC reader takes them"""
    from . import bibframe
    server = _server()
    r = next(bibframe.rows({server.ms_of(key)}), None)
    if not r:
        raise ValueError("This page is not in the catalogue yet, so there is no record to export.")
    F = [dict(tag=f["tag"], data=f["value"]) if f.get("control") else dict(tag=f["tag"], ind1=f.get("ind1") or " ", ind2=f.get("ind2") or " ", subfields=[[a, b] for a, b in f["subfields"] if b]) for f in r["fields"]]
    for f in F:                                                      # who and what it is elsewhere travels along: $0 the Library of Congress, $1 Wikidata
        f.get("subfields", []).extend(outside_links(f))
    return dict(key=server.known(key), leader=r.get("leader") or "00000ntm a2200000 i 4500", fields=F, url=r.get("source_url"), call=r.get("call_number"))


plain = lambda s: re.sub(r"[^0-9a-z\u0621-\u064a]", "", s.lower())


def match(call="", title="", url=""):
    """Pages of a record that is open in Moon: by its shelf number or its address, and by its title if neither is known"""
    server = _server()
    from .text import skeleton
    c, out = plain(call), []
    i = re.search(r"/bibliography/(\d+)", url or "")
    if c or i:
        out = [k for k, r in server.CAT.items() if not k.startswith("up_") and (c and plain(r["call"]) == c or i and k.split("_")[0] == i[1])]
    how = "number" if out else "title"
    t = " ".join(skeleton(w) for w in re.split(r"\s*/\s*", title)[0].split())
    if not out and len(t) >= 5:
        out = [k for k, r in server.CAT.items() if not k.startswith("up_") and r["title"] and " ".join(skeleton(w) for w in re.split(r"\s*/\s*", r["title"])[0].split()) == t]
    return dict(how=how, total=len(out), pages=[server.brief(k) for k in out[:12]])


def page(key):
    """The page, light enough for Moon: lines with their outline, and what was found"""
    server = _server()
    p = server.read(server.known(key))
    thin = lambda P: [P[i] for i in range(0, len(P), max(1, len(P) // 24))]
    return dict(**{k: p[k] for k in ("key", "title", "author", "call", "date", "script", "size")},
                lines=[dict(n=l["n"], text=l["text"], conf=l["conf"], fixed=l.get("fixed"), kind=l.get("kind"), poly=thin(l["poly"])) for l in p["lines"]], facts=server.wise_facts(key))


def guide(key):
    from . import guide as g, links
    server = _server()
    k = server.known(key)
    p, near, kept = server.read(k), None, {}
    if not k.startswith("up_") and links.ready():
        near = next((server.brief(i) for i, _ in links.near(server.ms_of(k), 4) if i in server.CAT and i != k), None)
    if server.WISE.exists():
        got = json.loads(server.WISE.read_text(encoding="utf-8"))
        kept = {l: got.get(f"{k}|{l}", {}).get("about", {}).get("topic") for l in ("ar", "en")}
    return dict(steps=g.steps(p, server.wise_facts(k), near, kept))


def ask(d):
    from . import ask as A, guide as g
    server = _server()
    with server.Talking() as t:
        k = server.known(d["key"])
        return g.ask(server.read(k), str(d["q"]), "en" if d.get("lang") == "en" else "ar", gpu=t.ours or A.loaded() or server._spare() >= 5600, facts=server.wise_facts(k))


def get(h, path, q):
    """-> True when the address was one of Moon's"""
    from . import index, intake
    server = _server()
    if path == "/moon/hello":
        h.out(dict(version=VERSION, manuscripts=sum(not k.startswith("up_") for k in server.CAT), read=index.connect().execute("select count(*) from page").fetchone()[0]))
    elif path == "/moon/search":
        d = server.search(q.get("q", ""), limit=int(q.get("limit", 40)))
        h.out(dict(total=d["total"], pages=d["pages"], read=d["read"], books=[b for b in d["books"] if not b["key"].startswith("up_")], lines=d["lines"]))
    elif path == "/moon/page":
        h.out(page(q["key"]))
    elif path == "/moon/guide":
        h.out(guide(q["key"]))
    elif path == "/moon/map":
        h.out(server.web(q["key"]))
    elif path == "/moon/share":
        h.out(server.web_share(q["kind"], q["what"], q["key"]))
    elif path == "/moon/record":
        h.out(record(q["key"]))
    elif path == "/moon/match":
        h.out(match(q.get("call", ""), q.get("title", ""), q.get("url", "")))
    elif path == "/moon/job":
        h.out(next((j for j in intake.show() if j["id"] == q["id"]), dict(id=q["id"], state="gone")))
    else:
        return False
    return True


def post(h, path, q, body):
    server = _server()
    if path == "/moon/photo":
        h.out(dict(id=server.receive(q.get("name", "page"), body)["id"]))
    elif path == "/moon/ask":
        h.out(ask(json.loads(body)))
    elif path == "/moon/about":
        h.stream(server.about_events(json.loads(body)))
    else:
        return False
    return True

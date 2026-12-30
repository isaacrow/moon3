"""The catalogue as linked data: BIBFRAME 2 (Work, Instance, Item) made from the MARC records, and what the reader found on
the pages as Web Annotations, kept apart and marked as made by a program.

python -m reader.bibframe check          turns every record and reads the result back
"""
import json
import re
import sys
import time
from collections import Counter
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

from . import ROOT, authority

NS = dict(bf="http://id.loc.gov/ontologies/bibframe/", rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#", rdfs="http://www.w3.org/2000/01/rdf-schema#", xsd="http://www.w3.org/2001/XMLSchema#",
          oa="http://www.w3.org/ns/oa#", dcterms="http://purl.org/dc/terms/", schema="http://schema.org/", prov="http://www.w3.org/ns/prov#",
          madsrdf="http://www.loc.gov/mads/rdf/v1#", owl="http://www.w3.org/2002/07/owl#", note="http://id.loc.gov/vocabulary/mnotetype/")
LOC = "http://id.loc.gov/vocabulary/"
KINDS = ("ttl", "jsonld", "rdf", "nt")
ROLE = (("ناسخ", "scr"), ("مؤلف", "aut"), ("مترجم", "trl"), ("شارح", "cwt"), ("محش", "ann"), ("مالك", "fmo"), ("واقف", "dnr"), ("مصحح", "crr"), ("خطاط", "cll"), ("جامع", "com"))
SAID = {"copyist": "Copyist", "about": "About"}


class Lit(str):
    lang = ""


def lit(s, lang=None):
    s = re.sub(r"\s+", " ", str(s)).strip()
    x = Lit(s)
    x.lang = ("ar" if re.search(r"[\u0600-\u06ff]", s) else "") if lang is None else lang
    return x


class Graph:
    def __init__(self, base):
        self.base, self.t, self.n = base, [], 0

    def add(self, s, p, o):
        if o is None or isinstance(o, Lit) and not o:
            return
        a, b = p.split(":")
        t = (s, NS[a] + b, o)
        if t not in self.t:
            self.t.append(t)

    def node(self, s, p, kind, label=None, **more):
        """A new thing hanging on s"""
        self.n += 1
        o = f"{self.base}{kind}-{self.n}"
        self.add(s, p, o)
        self.kind(o, "bf:" + kind)
        if label:
            self.add(o, "rdfs:label", lit(label))
        for k, v in more.items():
            self.add(o, "bf:" + k, v)
        return o

    def person(self, s, p, name, more, dates, kind="Person"):
        """Someone who is one and the same through the whole catalogue, tied to who they are in the world"""
        o, same = authority.person(name, dates)
        self.add(s, p, o)
        self.kind(o, "bf:" + kind)
        if not any(a == o and b == NS["rdfs"] + "label" for a, b, _ in self.t):
            self.add(o, "rdfs:label", lit("، ".join(x for x in (name, more, dates) if x)))
        for u in same:
            self.add(o, "owl:sameAs" if "wikidata" in u else "madsrdf:hasExactExternalAuthority", u)
        return o

    def about(self, s, parts, kind="Topic"):
        o, near, u, name = authority.subject(parts)
        self.add(s, "bf:subject", o)
        self.kind(o, "bf:" + kind)
        self.add(o, "rdfs:label", lit("--".join(parts)))
        if u:
            self.add(o, "madsrdf:" + {"=": "hasExactExternalAuthority", "~": "hasCloseExternalAuthority", "<": "hasBroaderExternalAuthority"}[near], u)
            self.add(u, "rdfs:label", lit(name, "en"))
        return o

    def kind(self, s, k):
        a, b = k.split(":")
        self.add(s, "rdf:type", NS[a] + b)


def fields(r, *tags):
    for f in r["fields"]:
        if f["tag"] in tags and not f.get("control"):
            yield f["tag"], f.get("subfields") or []


def one(sub, k):
    return next((v for a, v in sub if a == k and v and v.strip()), None)


tidy = lambda s: re.sub(r"\s+", " ", s or "").strip().rstrip("/:;،,=؛ ").strip()


def record(r, found=None):
    """r: one line of all_manuscripts.jsonl; found: [dict(kind, what, name, page)] from reader/links.py -> Graph"""
    top = r.get("source_url") or f"urn:manuscript:{quote(r['folder_name'])}"
    g = Graph(top + "#")
    W, I, T = g.base + "Work", g.base + "Instance", g.base + "Item"
    for s, L in ((W, ("bf:Work", "bf:Text")), (I, ("bf:Instance", "bf:Manuscript")), (T, ("bf:Item",))):
        for k in L:
            g.kind(s, k)
    g.add(W, "bf:hasInstance", I)
    g.add(I, "bf:instanceOf", W)
    g.add(I, "bf:hasItem", T)
    g.add(T, "bf:itemOf", I)
    uniform = next((tidy(one(s, "a")) for _, s in fields(r, "240", "130")), "")
    title = next((s for _, s in fields(r, "245")), [])
    main = tidy(one(title, "a"))
    for s, t in ((W, uniform or main), (I, main)):
        if t:
            g.add(s, "rdfs:label", lit(t))
            g.node(s, "bf:title", "Title", mainTitle=lit(t), partNumber=lit(tidy(one(title, "n"))), partName=lit(tidy(one(title, "p"))),
                   subtitle=lit(tidy(one(title, "b"))) if s == I else None)
    g.add(I, "bf:responsibilityStatement", lit(tidy(one(title, "c"))) if one(title, "c") else None)
    for _, s in fields(r, "246"):
        g.node(W, "bf:title", "VariantTitle", mainTitle=lit(tidy(one(s, "a")))) if tidy(one(s, "a")) else None
    fixed = next((f["value"] for f in r["fields"] if f["tag"] == "008"), "")
    spoken = [v[i:i + 3] for _, s in fields(r, "041") for k, v in s if k in "abh" and re.fullmatch(r"(ara|per|ota|tur|urd|eng|fre|lat|heb|syr|pre)+", v or "") for i in range(0, len(v), 3) if k != "h"]
    if m := re.search(r"(?:^|[^a-z])(ara|per|ota|tur|urd|mul)(?= |$)", fixed[-9:]):      # some records lost a letter or two on the way
        spoken.insert(0, m[1])
    for l in dict.fromkeys("fre" if l == "pre" else l for l in spoken):
        g.add(W, "bf:language", LOC + "languages/" + l)
    for tag, s in fields(r, "100", "700", "600", "110", "710"):
        name = tidy(one(s, "a"))
        if not name:
            continue
        said, kind = one(s, "e") or "", "Organization" if tag[1:] == "10" else "Person"
        dates, more = tidy(one(s, "d")), tidy(one(s, "c"))
        t = tidy(one(s, "t"))
        if t and tag != "100":                                       # another work: what this one explains, translates or answers
            how = tidy(one(s, "i")) or "related work"
            o = g.node(W, "bf:relation", "Relation")
            g.node(o, "bf:relationship", "Relationship", how)
            w = g.node(o, "bf:associatedResource", "Work", t)
            g.node(w, "bf:title", "Title", mainTitle=lit(t))
            c = g.node(w, "bf:contribution", "Contribution")
            g.person(c, "bf:agent", name, more, dates, kind)
        elif tag == "600":
            g.person(W, "bf:subject", name, more, dates, kind)
        else:
            code = next((c for a, c in ROLE if a in said), "aut" if tag == "100" else None)
            on = I if code in ("scr", "cll") else T if code in ("fmo", "dnr") else W       # who copied it belongs to this copy, not to the work
            c = g.node(on, "bf:contribution", "Contribution")
            if tag == "100":
                g.kind(c, "bf:PrimaryContribution")
            g.person(c, "bf:agent", name, more, dates, kind)
            if code:
                g.add(c, "bf:role", LOC + "relators/" + code)
            elif said:
                g.node(c, "bf:role", "Role", tidy(said).rstrip("."))
    for tag, s in fields(r, "650", "651", "630"):
        L = [re.sub(r"[\u200e\u200f]", "", tidy(v)).rstrip(". ") for k, v in s if k in "avxyznp" and tidy(v)]
        if L:
            g.about(W, L, {"651": "Place", "630": "Work"}.get(tag, "Topic"))
    for _, s in fields(r, "655"):
        g.node(W, "bf:genreForm", "GenreForm", tidy(one(s, "a")).rstrip(".")) if tidy(one(s, "a")) else None
    for _, s in fields(r, "050"):
        if one(s, "a"):
            c = g.node(W, "bf:classification", "ClassificationLcc", classificationPortion=lit(one(s, "a"), ""), itemPortion=lit(one(s, "b") or "", ""))
    for _, s in fields(r, "082"):
        if re.match(r"\d{3}", one(s, "a") or ""):
            g.node(W, "bf:classification", "ClassificationDdc", classificationPortion=lit(one(s, "a").strip(), ""))
    for _, s in fields(r, "043"):
        for k, v in s:
            if k == "a" and re.fullmatch(r"[a-z]-[a-z-]{2,5}", v.strip()):
                g.add(W, "bf:geographicCoverage", LOC + "geographicAreas/" + v.strip().rstrip("-"))
    g.add(I, "bf:issuance", LOC + "issuance/mono" if main else None)
    for tag, prop, where, vocabulary in (("336", "bf:content", W, "contentTypes/"), ("337", "bf:media", I, "mediaTypes/"), ("338", "bf:carrier", I, "carriers/")):
        for _, s in fields(r, tag):
            if re.fullmatch(r"[a-z]{1,4}", one(s, "b") or ""):
                g.add(where, prop, LOC + vocabulary + one(s, "b"))
    for _, s in fields(r, "264", "260"):
        if one(s, "c"):
            p = g.node(I, "bf:provisionActivity", "Production", date=lit(tidy(one(s, "c"))))
            if tidy(one(s, "a")):
                g.node(p, "bf:place", "Place", tidy(one(s, "a")))
    for _, s in fields(r, "300"):
        if tidy(one(s, "a")):
            g.node(I, "bf:extent", "Extent", tidy(one(s, "a")))
        g.add(I, "bf:dimensions", lit(tidy(one(s, "c"))) if one(s, "c") else None)
    for _, s in fields(r, "340"):
        if tidy(one(s, "a")):
            m = g.node(I, "bf:baseMaterial", "BaseMaterial", tidy(one(s, "a")))
            if "ورق" in one(s, "a"):
                g.add(m, "madsrdf:hasBroaderExternalAuthority", LOC + "mmaterial/pap")
        for k, v in s:                                               # the cataloguer sometimes put the script where the ink goes: the words decide
            v = tidy(v).rstrip(". ")
            if k not in "cgd" or not v:
                continue
            if v.startswith("خط"):
                g.node(I, "bf:productionMethod", "ProductionMethod", v)
                g.node(I, "bf:notation", "Script", v)
            elif "حبر" in v:
                g.add(g.node(I, "bf:appliedMaterial", "AppliedMaterial", v), "madsrdf:hasBroaderExternalAuthority", LOC + "mmaterial/ink")
            elif k == "g":
                g.node(I, "bf:colorContent", "ColorContent", v)
            else:
                g.node(I, "bf:note", "Note", v)
    for _, s in fields(r, "351"):
        t = tidy(one(s, "b") or one(s, "a")).rstrip(". ")
        if t:
            g.node(I, "bf:collectionArrangement", "CollectionArrangement", pattern=lit(t))
    for _, s in fields(r, "561"):
        g.add(T, "bf:custodialHistory", lit(tidy(one(s, "a"))) if one(s, "a") else None)
    for _, s in fields(r, "505"):
        g.node(W, "bf:tableOfContents", "TableOfContents", tidy(" ".join(v for k, v in s if k in "atrg")))
    for _, s in fields(r, "535"):                                    # other copies of the same text, and who keeps them
        t = "، ".join(x for x in (tidy(one(s, "a")), tidy(one(s, "c"))) if x)
        if t:
            g.node(I, "bf:note", "Note", "نسخة أخرى: " + t)
    for _, s in fields(r, "583"):                                    # repairs: what, when, where; the names of the staff stay out
        t = "؛ ".join(tidy(v).rstrip(". ") for k, v in s if k in "acdhij" and tidy(v))
        if t:
            g.kind(g.node(T, "bf:note", "Note", t), "note:action")
    for _, s in fields(r, "740", "776"):
        t = tidy(one(s, "t") or (one(s, "a") if not one(s, "d") else "")).rstrip(". ")
        if t:
            other = any(k in "tdh" for k, _ in s)
            o = g.node(I if other else W, "bf:relation", "Relation")
            g.node(o, "bf:relationship", "Relationship", tidy(one(s, "i")) or ("متاح ايضا" if other else "عنوان مرتبط"))
            w = g.node(o, "bf:associatedResource", "Instance" if other else "Work", t, responsibilityStatement=lit(tidy(one(s, "a"))) if other else None,
                       editionStatement=lit(tidy(one(s, "b"))), provisionActivityStatement=lit(tidy(one(s, "d"))))
            g.node(w, "bf:title", "Title", mainTitle=lit(t))
    for tag, s in fields(r, "500", "510", "520", "525", "541", "546", "562", "563", "590", "591", "592"):
        t = " ".join(v.strip() for k, v in s if k not in "0123456789u" and v)
        if t:
            g.node(T if tag in ("541", "562", "563") else I, "bf:note", "Summary" if tag == "520" else "Note", t)
    c = next((one(s, "a") for _, s in fields(r, "098", "099", "090") if one(s, "a")), r.get("call_number"))
    if c:
        g.node(T, "bf:identifiedBy", "ShelfMark", **{}) and g.add(f"{g.base}ShelfMark-{g.n}", "rdf:value", lit(c, ""))
    for _, s in fields(r, "949"):
        if len(tidy(one(s, "a")).rstrip(".")) > 3 and not re.search(r"\d", one(s, "a")):
            who = tidy(one(s, "a")).rstrip(". ")
            g.person(T, "bf:heldBy", "مكتبة العتبة العباسية المقدسة" if re.search("العتبة ا?لعباس", who) else who, "", "", "Organization")
            break
    g.add(T, "bf:electronicLocator", r.get("source_url"))
    a = g.node(I, "bf:adminMetadata", "AdminMetadata")
    g.node(a, "bf:identifiedBy", "Local")
    g.add(f"{g.base}Local-{g.n}", "rdf:value", lit(r.get("bib_id") or r["folder_name"], ""))
    if any(one(s, "b") == "ara" for _, s in fields(r, "040")):
        g.add(a, "bf:descriptionLanguage", LOC + "languages/ara")
    for _, s in fields(r, "035"):                                    # its number in the library's older system
        if m := re.fullmatch(r"\((\w+)\)\s*(\S+)", (one(s, "a") or "").strip()):
            x = g.node(a, "bf:identifiedBy", "Local")
            g.add(x, "rdf:value", lit(m[2], ""))
            g.node(x, "bf:source", "Source", m[1])
    s = next((s for _, s in fields(r, "040")), [])
    if one(s, "a") == "IQ-KaCCS":                                    # the shrine's cataloguing centre has its own entry in Washington
        g.add(a, "bf:assigner", LOC + "organizations/iqkaccs")
    elif one(s, "a"):
        g.node(a, "bf:assigner", "Agent", one(s, "a"))
    if one(s, "e") == "rda":
        g.add(a, "bf:descriptionConventions", LOC + "descriptionConventions/rda")
    for i, x in enumerate(found or [], 1):                           # not cataloguing: said by the program, to be checked by a person
        n = f"{g.base}found-{i}"
        g.kind(n, "oa:Annotation")
        g.add(n, "oa:hasTarget", I)
        g.add(n, "oa:motivatedBy", NS["oa"] + ("identifying" if x["kind"] == "person" else "linking"))
        if x["kind"] == "verse":
            b = "https://quran.com/" + x["what"].replace(":", "/")
            g.add(n, "oa:hasBody", b)
            g.add(b, "rdfs:label", lit(x["name"]))
        else:
            b = f"{n}-body"
            g.add(n, "oa:hasBody", b)
            g.kind(b, "schema:Person" if x["kind"] == "person" else "schema:Quotation")
            g.add(b, "schema:name" if x["kind"] == "person" else "schema:text", lit(x["name"]))
            if x["kind"] == "hadith":
                book, v, p = x["what"].split("|")
                g.add(b, "dcterms:source", lit(f"{book}, vol. {v}, p. {p}"))
        g.add(n, "dcterms:description", lit("Found by a program on the photographed page; not checked by a cataloguer.", "en"))
    return g


# ---------------------------------------------------------------- written out
def _nt(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")


def nt(G):
    o = lambda x: f'"{_nt(x)}"' + (f"@{x.lang}" if x.lang else "") if isinstance(x, Lit) else f"<{x}>"
    return "".join(f"<{s}> <{p}> {o(x)} .\n" for g in G for s, p, x in g.t)


def _short(u):
    for k, v in NS.items():
        if u.startswith(v) and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", u[len(v):]):
            return f"{k}:{u[len(v):]}"


def _things(g):
    out = {}
    for s, p, o in g.t:
        out.setdefault(s, {}).setdefault(p, []).append(o)
    return out


def ttl(G):
    out = [f"@prefix {k}: <{v}> .\n" for k, v in NS.items()]
    o = lambda x: f'"{_nt(x)}"' + (f"@{x.lang}" if x.lang else "") if isinstance(x, Lit) else _short(x) or f"<{x}>"
    for g in G:
        for s, P in _things(g).items():
            out.append(f"\n<{s}>\n    " + " ;\n    ".join(("a" if p == NS["rdf"] + "type" else _short(p)) + " " + ", ".join(map(o, L)) for p, L in P.items()) + " .\n")
    return "".join(out)


def jsonld(G):
    o = lambda x: ({"@value": str(x), "@language": x.lang} if x.lang else str(x)) if isinstance(x, Lit) else {"@id": x}
    L = [{"@id": s, **{("@type" if p == NS["rdf"] + "type" else _short(p)): [_short(x) for x in v] if p == NS["rdf"] + "type" else [o(x) for x in v] for p, v in P.items()}} for g in G for s, P in _things(g).items()]
    return json.dumps({"@context": NS, "@graph": L}, ensure_ascii=False, indent=1)


def rdf(G):
    clean = lambda s: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<rdf:RDF ' + " ".join(f'xmlns:{k}="{v}"' for k, v in NS.items()) + ">\n"]
    for g in G:
        for s, P in _things(g).items():
            out.append(f"<rdf:Description rdf:about={quoteattr(s)}>\n")
            for p, L in P.items():
                for x in L:
                    q = _short(p)
                    out.append(f"  <{q}" + (f' xml:lang="{x.lang}"' if x.lang else "") + f">{escape(clean(x))}</{q}>\n" if isinstance(x, Lit) else f"  <{q} rdf:resource={quoteattr(x)}/>\n")
            out.append("</rdf:Description>\n")
    return "".join(out) + "</rdf:RDF>\n"


WRITE = dict(ttl=(ttl, "text/turtle"), jsonld=(jsonld, "application/ld+json"), rdf=(rdf, "application/rdf+xml"), nt=(nt, "application/n-triples"))


def rows(ids=None):
    from .catalog import PICS
    with open(PICS / "all_manuscripts.jsonl", encoding="utf-8-sig") as f:
        for l in f:
            r = json.loads(l)
            if ids is None or r["folder_name"] in ids:
                yield r


def found(ms):
    from . import links
    return [dict(x, kind=k) for k, L in links.ties(ms, 40).items() for x in L] if links.DB.exists() else []


def whole(to):
    """The whole catalogue as one zip of N-Triples, a thousand records in each file"""
    import zipfile
    L, n = list(rows()), 0
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for i in range(0, len(L), 1000):
            G = [record(r, found(r["folder_name"])) for r in L[i:i + 1000]]
            n += sum(len(g.t) for g in G)
            z.writestr(f"manuscripts-{i // 1000 + 1:02d}.nt", nt(G))
    return n


def tally(G):
    """What is tied to the world outside, over all records"""
    c, seen, tied = Counter(), {k: set() for k in ("person", "subject")}, {k: set() for k in ("person", "subject")}
    P = NS["bf"] + "Person"
    for g in G:
        kind = {s: o for s, p, o in g.t if p == NS["rdf"] + "type" and s.startswith("urn:uuid:")}
        out = {s for s, p, o in g.t if s.startswith("urn:uuid:") and (p == NS["owl"] + "sameAs" or "ExternalAuthority" in p)}
        for s, p, o in g.t:
            if p == NS["owl"] + "sameAs" or "ExternalAuthority" in p:
                c["wikidata" if "wikidata" in o else "viaf" if "viaf" in o else "lc names" if "/names/" in o else "lc subjects" if "/subjects/" in o else "lc other"] += 1
            elif isinstance(o, str) and not isinstance(o, Lit) and o.startswith(LOC):
                c["lc vocabulary"] += 1
            if p in (NS["bf"] + "agent", NS["bf"] + "subject") and o in kind:
                k = "person" if kind[o] == P else "subject" if p.endswith("subject") else None
                if k:
                    seen[k].add(o)
                    c[k + " mentions"] += 1
                    if o in out:
                        tied[k].add(o)
                        c[k + " mentions tied"] += 1
        c["records"] += 1
        c["records tied by a person or subject"] += bool(out)
        c["records with any outside link"] += any(not isinstance(o, Lit) and re.match(r"http://(id\.loc|www\.wikidata|viaf)", o) and not o.startswith(NS["bf"]) for _, _, o in g.t)
    return dict(c, **{k + "s": len(v) for k, v in seen.items()}, **{k + "s tied": len(v) for k, v in tied.items()})


def check():
    import xml.etree.ElementTree as X
    t, n, bad = time.time(), 0, []
    line = re.compile(r'<[^<>"{}|^`\\\s]+> <[^<>"{}|^`\\\s]+> (?:<[^<>"{}|^`\\\s]+>|"(?:[^"\\\n\r]|\\.)*"(?:@[a-z]+)?) \.')
    L, whole_ = list(rows()), []
    for r in L:
        G = [record(r, found(r["folder_name"]))]
        whole_ += G
        k = len(G[0].t)
        n += k
        N = nt(G).splitlines()
        J = json.loads(jsonld(G))["@graph"]
        x = X.fromstring(rdf(G))
        same = sum(len(v) for d in J for p, v in d.items() if p != "@id") == k == len(N) == sum(len(d) for d in x)
        if not same or not all(line.fullmatch(l) for l in N) or not any(p == NS["bf"] + "title" for _, p, _ in G[0].t):
            bad.append(r["folder_name"])
    print(len(L), "records", n, "statements; wrong:", len(bad), bad[:8], round(time.time() - t), "s")
    T = tally(whole_)
    (authority.D / "tally.json").write_text(json.dumps(T, indent=1), encoding="utf-8")
    print(T)


if __name__ == "__main__":
    check()

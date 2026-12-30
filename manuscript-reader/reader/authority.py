"""Real links for the catalogue: who a person is at Wikidata, the Library of Congress and VIAF, and which Library of Congress
subject a heading is.   -> data/authority/people.json, subjects.txt (written by hand), lc.json (each one checked at id.loc.gov)

python -m reader.authority fetch     people of the Muslim world out of Wikidata, by groups; no name of ours is sent
python -m reader.authority build     ties a name to a person when the name AND the year of death agree, and nobody else fits
python -m reader.authority test      the same with the years moved, to see how often a wrong person would pass

A name without a year is never tied to anyone outside. Inside, the same name is one person through the whole catalogue.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict

from . import ROOT

D = ROOT / "data/authority"
WD, LCN, VIAF = "http://www.wikidata.org/entity/", "http://id.loc.gov/authorities/names/", "http://viaf.org/viaf/"
MINE = uuid.UUID("6f1d3c1e-0f3e-5b0e-9a53-2d1f5b8c7a10")               # the names made here hang on this one
_c = {}


def fold(s):
    s = re.sub(r"[\u064b-\u065f\u0670\u0640\u200c-\u200f]", "", s or "")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = s.translate(str.maketrans("أإآٱىیکةؤئ", "ااااييكهوي"))
    s = re.sub(r"\bعبد ال", "عبدال", s)
    return re.sub(r"[^\u0621-\u064a ]", " ", s).split()


SMALL = {"بن", "ابن", "ابو", "ابي", "ابا", "بنت", "ام", "الشيخ", "السيد", "الامام", "الحاج", "المولي", "ملا", "الدين", "الله", "الملا", "آل", "ال", "و"}
bare = lambda w: w[2:] if w.startswith("ال") and len(w) > 4 else w
core = lambda T: {bare(w) for w in T if w not in SMALL}


def years(d):
    """'602-676 هجري' -> (birth, death) in our years, as (from, to); None where it is not said"""
    d = (d or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if "قبل" in d or "ق.هـ" in d:
        m = re.search(r"-\s*(\d{1,4})", d)
        N = [None, int(m[1])] if m else [None, None]
    else:
        m = re.search(r"(\d{2,4})\s*-\s*(\d{2,4})", d)
        x = re.search(r"\d{2,4}", d)
        N = [int(m[1]), int(m[2])] if m else [None, int(x[0])] if x and re.search(r"توفي|ت\b|-\s*\d", d) else [None, None]
        if m and N[0] > N[1] and "ميلاد" not in d:                   # typed the wrong way round: 750-680
            N.reverse()
    if None not in N and not 5 < N[1] - N[0] < 125:
        N[0] = None
    if "ميلاد" in d or N[1] and N[1] > 1450:
        return [(n, n) if n else None for n in N]
    return [(int(n * .970225 + 621.54), int(n * .970225 + 622.54)) if n else None for n in N]


def who(name, more="", dates=""):
    """One key for one person through the catalogue, whatever the full stops and hamzas"""
    y = years(dates)[1]
    return " ".join(fold(name)) + (f"|{y[0]}" if y else "")


def people():
    """key -> dict(name, dates, n): every person of the catalogue"""
    from . import bibframe as b
    out = {}
    for r in b.rows():
        for _, s in b.fields(r, "100", "700", "600"):
            n = b.tidy(b.one(s, "a"))
            if n:
                d = b.tidy(b.one(s, "d"))
                x = out.setdefault(who(n, "", d), dict(name=n, dates=d, n=0))
                x["n"] += 1
    return out


GROUPS = {"P1412": "Q13955 Q9168 Q36730 Q256", "P140": "Q432 Q9585 Q483654 Q9603 Q483978", "P106": "Q1999841 Q11774202 Q3621491 Q12059906 Q4964182 Q432386",
          "P27": "Q12560 Q243610 Q794 Q796 Q79 Q858 Q822 Q33296 Q801 Q851 Q805 Q1028 Q124943", "P103": "Q13955 Q9168"}      # language, faith, calling, country


def sparql(q, name):
    f = D / "raw" / (name + ".json")
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    for n in range(3):
        try:
            r = urllib.request.Request("https://query.wikidata.org/sparql", urllib.parse.urlencode({"query": q}).encode(), {"Accept": "application/sparql-results+json", "User-Agent": "manuscript-catalogue-linker/1.0"})
            with urllib.request.urlopen(r, timeout=62) as a:
                R = [{k: v["value"] for k, v in b.items()} for b in json.load(a)["results"]["bindings"]]
            f.write_text(json.dumps(R, ensure_ascii=False), encoding="utf-8")
            return R
        except urllib.error.HTTPError as e:
            time.sleep(int(e.headers.get("Retry-After") or 5) + 1)
        except (OSError, ValueError) as e:
            print(name, e, flush=True)
            time.sleep(3)
    return []


def fetch():
    """Everyone who may be meant: people of the Muslim world, and anybody with an Arabic name there who died before 1500"""
    from concurrent.futures import ThreadPoolExecutor
    (D / "raw").mkdir(exist_ok=True)
    L = [(f"{p}-{v}", f"?p wdt:{p} wd:{v}; wdt:P31 wd:Q5; wdt:P570 ?d. FILTER(YEAR(?d)>=1480 && YEAR(?d)<1960)") for p, V in GROUPS.items() for v in V.split()]
    L += [(f"y-{a}", f'?p wdt:P570 ?d. hint:Prior hint:rangeSafe true. FILTER(?d>="{a:04d}-01-01T00:00:00Z"^^xsd:dateTime && ?d<"{b:04d}-01-01T00:00:00Z"^^xsd:dateTime) ?p wdt:P31 wd:Q5; rdfs:label ?x. FILTER(LANG(?x)="ar")')
          for a, b in ((550, 800), (800, 950), (950, 1100), (1100, 1200), (1200, 1300), (1300, 1400), (1400, 1500))]
    Q = [(f"n-{k}", f'SELECT DISTINCT ?p ?n WHERE{{{w} ?p rdfs:label ?n FILTER(LANG(?n) IN("ar","fa"))}}') for k, w in L] + \
        [(f"a-{k}", f'SELECT DISTINCT ?p ?n WHERE{{{w} ?p skos:altLabel ?n FILTER(LANG(?n) IN("ar","fa"))}}') for k, w in L] + \
        [(f"f-{k}", f"SELECT DISTINCT ?p ?e ?ep WHERE{{{w} ?p p:P570/psv:P570 [wikibase:timeValue ?e; wikibase:timePrecision ?ep]}}") for k, w in L] + \
        [(f"b-{k}", f"SELECT DISTINCT ?p ?b ?bp WHERE{{{w} ?p p:P569/psv:P569 [wikibase:timeValue ?b; wikibase:timePrecision ?bp]}}") for k, w in L] + \
        [(f"{c}-{k}", f"SELECT DISTINCT ?p ?{c} WHERE{{{w} ?p wdt:{P} ?{c}}}") for c, P in (("l", "P244"), ("v", "P214")) for k, w in L]
    t = time.time()
    with ThreadPoolExecutor(3) as x:
        for (n, _), R in zip(Q, x.map(lambda q: sparql(q[1], q[0]), Q)):
            print(n, len(R), round(time.time() - t), flush=True)
    print("done", flush=True)


def known():
    """id -> names, years of birth and death, Library of Congress and VIAF numbers"""
    E = {}
    for f in (D / "raw").glob("*.json"):
        for r in json.loads(f.read_text(encoding="utf-8")):
            e = E.setdefault(r["p"][31:], dict(names=[], born=[], died=[], lc=[], viaf=[]))
            for k, a, b in (("born", "b", "bp"), ("died", "e", "ep")):
                if a in r and (m := re.match(r"(\d{4})-", r[a])) and (int(m[1]), int(r[b])) not in e[k]:
                    e[k].append((int(m[1]), int(r[b])))
            for k, a in (("names", "n"), ("lc", "l"), ("viaf", "v")):
                if a in r and r[a] not in e[k]:
                    e[k].append(r[a])
    return {q: e for q, e in E.items() if e["names"] and e["died"]}


def near(span, L, room):
    """Does one of these years fall into the span? A century or a decade only is no evidence."""
    return any(p >= 9 and span[0] - room <= y <= span[1] + room for y, p in L)


def fits(x, e, move=0):
    """How well a person of Wikidata fits a name of the catalogue: 0 not at all"""
    b, d = years(x["dates"])
    if not d or not near((d[0] + move, d[1] + move), e["died"], 1):
        return 0
    born = 0
    if b and any(p >= 9 for _, p in e["born"]):
        born = 1 if near((b[0] + move, b[1] + move), e["born"], 2) else 0 if near((b[0] + move, b[1] + move), e["born"], 15) else -2
    a, _, c = x["name"].partition("،")
    known, given, best = core(fold(a)), core(fold(c)), 0
    O = known | given
    for n in e["names"]:
        N = core(fold(n))
        same = N & O
        if not N or not same:
            continue
        first = next((bare(w) for w in fold(c) if w not in SMALL), None)
        s = len(same) + (1 if known and known <= N else 0) + (.5 if first in N else 0) - .75 * len(N - O)
        best = max(best, s)
    s, line = best + born, given_name(x, e)
    return s if s >= 3 and (line >= 2 or line and born > 0) else 0


def given_name(x, e):
    """How many of the person's own name and his fathers' stand, in that order, in one form of the name"""
    a, _, c = x["name"].partition("،")
    want, most = [bare(w) for w in fold(c or a) if w not in SMALL][:3], 0
    for n in e["names"]:
        have = [bare(w) for w in fold(n) if w not in SMALL]
        if want and want[0] in have:
            i = have.index(want[0])
            if len(want) > 1 and want[1] in have[:i]:                 # his father's name before his own: that is another man, often the father
                continue
            k = 1
            for w in want[1:]:
                if w in have[i + 1:]:
                    i, k = have.index(w, i + 1), k + 1
            most = max(most, k)
    return most


def match(P, ent, move=0):
    """key -> id, for the names that fit one person clearly better than any other"""
    by = defaultdict(set)                                             # all people by the year they died, so that a better one is never overlooked
    for q, e in ent.items():
        for y, p in e["died"]:
            if p >= 9:
                by[y].add(q)
    out = {}
    for k, x in P.items():
        d = years(x["dates"])[1]
        if not d:
            continue
        S = sorted(((fits(x, ent[q], move), q) for y in range(d[0] - 1 + move, d[1] + 2 + move) for q in by[y]), reverse=True)
        S = [s for i, s in enumerate(S) if s[0] and s[1] not in {z[1] for z in S[:i]}]
        if S and (len(S) == 1 or S[0][0] >= S[1][0] + 1):
            out[k] = S[0][1]
    return out


def build():
    P, ent = people(), known()
    M = match(P, ent)
    out = {k: dict(wd=q, lc=ent[q]["lc"][:1], viaf=ent[q]["viaf"][:1]) for k, q in M.items()}
    (D / "people.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    dated = {k for k, x in P.items() if years(x["dates"])[1]}
    use = lambda K: sum(P[k]["n"] for k in K)
    print(f"{len(P)} people, {len(dated)} with a year of death; tied {len(out)} ({use(out)} of {use(P)} mentions; of dated ones {use(dated)}); with LC {sum(bool(x['lc']) for x in out.values())}, VIAF {sum(bool(x['viaf']) for x in out.values())}")


def test():
    P, ent = people(), known()
    print("tied", len(match(P, ent)), "| years moved by 9, 14, -9, -14 (all of these are wrong):", [len(match(P, ent, m)) for m in (9, 14, -9, -14)])


# ---------------------------------------------------------------- used by reader/bibframe.py
def _file(n):
    f = D / n
    t = f.stat().st_mtime if f.exists() else 0
    if _c.get(n, (None,))[0] != t:
        _c[n] = t, json.loads(f.read_text(encoding="utf-8")) if t and n.endswith("json") else f.read_text(encoding="utf-8") if t else {}
    return _c[n][1]


def person(name, dates):
    """(its one address here, [the same person elsewhere])"""
    k = who(name, "", dates)
    x = _file("people.json").get(k)
    return "urn:uuid:" + str(uuid.uuid5(MINE, "person " + k)), ([WD + x["wd"]] + [LCN + i.replace(" ", "") for i in x["lc"]] + [VIAF + i for i in x["viaf"]] if x else [])


def subject(parts):
    """['اللغة العربية', 'نحو', 'مخطوطات'] -> (its one address here, how close, the Library of Congress address, its name there)"""
    P = [re.sub(r"[\s\u200e\u200f]+", " ", p).strip(" .") for p in parts]
    u = "urn:uuid:" + str(uuid.uuid5(MINE, "subject " + "--".join(P)))
    T = _file("subjects.txt")
    if not T:
        return u, None, None, None
    if _c.get("table", (None,))[0] is not T:
        _c["table"] = T, {a: (r, l) for a, r, l in (x.split("|") for x in T.splitlines() if x.count("|") == 2 and x[0] != "#")}
    table, lc = _c["table"][1], _file("lc.json")
    P = [p for p in P if not re.fullmatch(r"(ال)?مخطوطات", p)] or P
    for n in (2, 1):
        if len(P) >= n and (x := table.get("/".join(P[:n]))) and lc.get(x[1]):
            return u, "<" if len(P) > n else x[0], *lc[x[1]]
    return u, None, None, None


if __name__ == "__main__":
    D.mkdir(parents=True, exist_ok=True)
    dict(fetch=fetch, build=build, test=test)[sys.argv[1] if len(sys.argv) > 1 else "build"]()

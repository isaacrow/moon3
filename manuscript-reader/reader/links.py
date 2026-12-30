"""Which manuscripts belong together, and why.   python -m reader.links build   -> data/links.db, data/meaning.npz  (about two minutes)

Each manuscript is tied to people named on its pages (reader/wise.py), to verses and hadith quoted there (reader/finds.py)
and to its catalogue record (reader/discover.py). "Close in meaning" is a map learned by the computer: the words of each
manuscript are pressed into 160 numbers learned from this collection alone (tf-idf, then a truncated SVD), so that texts on
one subject lie near each other even when they share few exact words.
python -m reader.links test       does the nearest one in meaning carry the same subject in the catalogue?
"""
import json
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict

import numpy as np

from . import ROOT
from .text import skeleton

DB, VEC = ROOT / "data/links.db", ROOT / "data/meaning.npz"
_c = {}


def subjects():
    """manuscript -> subject headings of the catalogue record"""
    from .catalog import PICS
    out = {}
    with open(PICS / "all_manuscripts.jsonl", encoding="utf-8-sig") as f:
        for l in f:
            r = json.loads(l)
            out[r["folder_name"]] = [re.sub(r"\s+", " ", v).strip(" .،") for fl in r["fields"] if fl["tag"] == "650" for k, v in fl.get("subfields", []) if k == "a"]
    return out


def subjects_of(ms):
    if "subjects" not in _c:
        _c["subjects"] = subjects()
    return _c["subjects"].get(ms, [])


def texts():
    from .catalog import records
    from .harvest import key_of
    own = {key_of(r, i): r["id"] for r in records() for i, _ in enumerate(r["files"])}
    T = defaultdict(list)
    for p, t in sqlite3.connect(ROOT / "data/readings.db").execute("select page,text from line where conf>.7 order by page,n"):
        T[p].append(t)
    return own, {p: " ".join(v) for p, v in T.items()}


def build():
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer
    from . import wise
    from .shelf import STOP, stem
    t0 = time.time()
    own, T = texts()
    c = sqlite3.connect(DB.with_suffix(".part"))
    c.executescript("drop table if exists tie; create table tie(ms text, kind text, what text, name text, page text)")
    for p, t in T.items():
        ms = own.get(p, p)
        for x in wise.people(t.split()):
            who = x["who"] or x["says"][0]
            n = re.sub(r"^[\[\]\d\s–.-]+", "", who["name"])
            c.execute("insert into tie values(?,?,?,?,?)", (ms, "person", " ".join(skeleton(w) for w in n.split()[:7]), n, p))
    print("people", round(time.time() - t0), "s", flush=True)
    for p, f in sqlite3.connect(ROOT / "data/finds.db").execute("select page,found from page where verses>0 or sayings>0"):
        ms, f = own.get(p, p), json.loads(f)
        for v in f.get("verses", []):
            c.execute("insert into tie values(?,?,?,?,?)", (ms, "verse", f"{v['sura']}:{v['verse']}", f"{v['name']} {v['verse']}", p))
        for h in f.get("sayings", []):
            if h.get("page"):
                c.execute("insert into tie values(?,?,?,?,?)", (ms, "hadith", f"{h['book']['en']}|{h['volume']}|{h['page']}", " ".join(h["text"].split()[:9]), p))
    c.execute("create index a on tie(ms)")
    c.execute("create index b on tie(kind,what)")
    c.commit()
    c.close()
    DB.with_suffix(".part").replace(DB)
    D = defaultdict(list)
    for p, t in T.items():
        D[own.get(p, p)].append(t)
    K = [k for k, v in D.items() if sum(len(x.split()) for x in v) >= 40]
    W = [" ".join(stem(skeleton(w)) for x in D[k] for w in x.split() if len(skeleton(w)) > 2 and skeleton(w) not in STOP) for k in K]
    X = TfidfVectorizer(token_pattern=r"\S+", min_df=4, max_df=.15, sublinear_tf=True).fit_transform(W)
    V = TruncatedSVD(160, random_state=0).fit_transform(X)
    V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
    part = VEC.with_name("meaning.part.npz")
    np.savez_compressed(part, keys=np.array(K), v=V.astype(np.float16))
    part.replace(VEC)
    print(len(K), "manuscripts by meaning,", X.shape[1], "words", round(time.time() - t0), "s")


def ready():
    return DB.exists() and VEC.exists()


def _vec():
    if _c.get("at") != VEC.stat().st_mtime:
        z = np.load(VEC)
        K = [str(k) for k in z["keys"]]
        _c.update(K=K, at_={k: i for i, k in enumerate(K)}, v=z["v"].astype(np.float32), at=VEC.stat().st_mtime)
    return _c


def near(ms, n=6, least=.45):
    """[(manuscript, how close)]"""
    q = _vec()
    i = q["at_"].get(ms)
    if i is None:
        return []
    s = q["v"] @ q["v"][i]
    return [(q["K"][j], round(float(s[j]), 2)) for j in np.argsort(-s)[:n + 1] if j != i and s[j] >= least][:n]


def ties(ms, most=6):
    """kind -> [dict(what, name, page, others)], the rarest first: what few share says most"""
    c = sqlite3.connect(DB)
    out = defaultdict(list)
    for kind, what, name, page in c.execute("select kind,what,min(name),min(page) from tie where ms=? group by kind,what", (ms,)):
        n = c.execute("select count(distinct ms) from tie where kind=? and what=?", (kind, what)).fetchone()[0]
        out[kind].append(dict(what=what, name=name, page=page, others=n - 1))
    return {k: sorted(v, key=lambda x: (x["others"] == 0, x["others"]))[:most] for k, v in out.items()}


def share(kind, what, but=None, most=40):
    """The manuscripts that name this person or quote this verse or hadith"""
    return [m for m, in sqlite3.connect(DB).execute("select distinct ms from tie where kind=? and what=? and ms<>? limit ?", (kind, what, but or "", most))]


def test():
    S, q = subjects(), _vec()
    n = Counter(s for v in S.values() for s in set(v))
    K = [i for i, k in enumerate(q["K"]) if any(3 <= n[s] <= 400 for s in S.get(k, []))]
    ok = lambda i, j: bool(set(S.get(q["K"][i], [])) & set(S.get(q["K"][j], [])))
    rng = np.random.default_rng(0)
    A = rng.choice(K, min(1500, len(K)), replace=False)
    s = q["v"][A] @ q["v"].T
    s[np.arange(len(A)), A] = -1
    J = s.argmax(1)
    print(f"nearest in meaning has the same subject heading: {np.mean([ok(i, j) for i, j in zip(A, J)]):.0%}; by chance {np.mean([ok(i, j) for i, j in zip(A, rng.choice(K, len(A)))]):.0%}; of {len(A)}")


if __name__ == "__main__":
    {"build": build, "test": test}[(sys.argv + ["test"])[1]]()

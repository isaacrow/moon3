"""Read the whole collection into a searchable index.  python -m reader.index"""
from . import ROOT
import json
import sqlite3
import time

from .text import skeleton

DB = ROOT / "data/readings.db"


def connect():
    c = sqlite3.connect(DB, timeout=30)
    c.executescript("""create table if not exists line(page text, n int, text text, skel text, conf real, chars text,
                       primary key(page, n)) without rowid;
                       create table if not exists mended(page text, n int, was text, now text);
                       create index if not exists mended_page on mended(page);
                       create table if not exists page(page text primary key, model text, conf real);
                       pragma journal_mode=wal;""")
    return c


def stamp(rec):
    """Identifies the model that produced a reading, so old readings refresh after training."""
    from pathlib import Path
    p = Path(rec.name)
    return f"best-{int(p.stat().st_mtime)}" if p.exists() else rec.name


def pack_chars(rec, lp_chars, im):
    """[[char, x0, x1, conf]] in reading order; x is the fraction along the line, left to right."""
    st, w = im.width + 32, im.width
    T = rec.steps(im)
    f = lambda t: round(min(1, max(0, (t / T * st - 16) / w)), 4)
    out = [[c, f(a), f(b + 1), round(p, 3)] for c, a, b, p in lp_chars[::-1]]
    i = 0
    while i < len(out):                                              # numbers are written left to right inside the line
        j = i
        while j < len(out) and out[j][0].isdigit():
            j += 1
        out[i:j] = out[i:j][::-1]
        i = max(j, i + 1)
    return out


def save(c, rec, key, ims, out, careful=False):
    """careful: marked with + so that a quick reading does not replace it, with ++ when both readers read it"""
    both = getattr(out, "changes", None)
    c.execute("delete from mended where page=?", (key,))
    c.executemany("insert into mended values(?,?,?,?)", [(key, i, a, b) for i, L in enumerate(both or ()) for a, b in L])
    c.execute("delete from line where page=?", (key,))
    c.executemany("insert into line values(?,?,?,?,?,?)",
                  [(key, i, t, skeleton(t), round(p, 3), json.dumps(pack_chars(rec, ch, im), ensure_ascii=False))
                   for i, ((t, p, ch), im) in enumerate(zip(out, ims))])
    ps = [p for t, p, _ in out if len(t) > 5]
    c.execute("insert or replace into page values(?,?,?)", (key, stamp(rec) + ("++" if both is not None else "+" * careful), sum(ps) / len(ps) if ps else 0))
    c.commit()


def main():
    from . import careful
    from .core import open_reader
    from .harvest import PAGES, page_crops
    rec, c, t, n = open_reader(), connect(), time.time(), 0
    done = {p for p, in c.execute("select page from page where model in (?,?,?)", (stamp(rec), stamp(rec) + "+", stamp(rec) + "++"))}
    slow = {p for p, in c.execute("select page from page where model like '%+'")}     # read carefully before: again so
    keys = [f.stem for f in sorted(PAGES.glob("*.json")) if f.stem not in done]
    print(rec.name, len(keys), "pages to read", flush=True)
    for k in keys:
        try:
            _, _, ims = page_crops(k)
        except (OSError, ValueError) as e:                      # one damaged file must not stop the rest
            print("skipped", k, e, flush=True)
            continue
        out, was = careful.page(rec, k, ims, k in slow)
        save(c, rec, k, ims, out, was)
        n += 1
        if n % 500 == 0:
            print(f"{n}/{len(keys)} {time.time() - t:.0f}s", flush=True)
    print("done", n, f"{time.time() - t:.0f}s", c.execute("select count(*), avg(conf) from line where length(text)>5").fetchone())


if __name__ == "__main__":
    main()

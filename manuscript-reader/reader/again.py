"""Reads the collection again with both readers and the words of the books.   python -m reader.again [how many]

The least sure pages first. The earlier text of every line is kept in data/before.db. It can be stopped at any moment
and goes on where it was, rests between pages, and waits while someone else needs the graphics card.
"""
import os
import sqlite3
import subprocess
import sys
import time
import zlib

from . import QUIET, ROOT, index, quiet

BEFORE, STOP, REST = ROOT / "data/before.db", ROOT / "runs/again.stop", .6


def before():
    c = sqlite3.connect(BEFORE, timeout=30)
    c.execute("create table if not exists page(page text primary key, model text, conf real, lines blob)")
    return c


def keep(c, b, key):
    """The text as it was, once: a second re-reading does not cover the first one's record"""
    import json
    m = c.execute("select model,conf from page where page=?", (key,)).fetchone()
    L = c.execute("select n,text,conf from line where page=? order by n", (key,)).fetchall()
    b.execute("insert or ignore into page values(?,?,?,?)", (key, *m, zlib.compress(json.dumps(L, ensure_ascii=False).encode(), 9)))
    b.commit()


def earlier(key):
    """{line: (text, how sure)} from before the re-reading"""
    import json
    if not BEFORE.exists():
        return {}
    r = before().execute("select lines from page where page=?", (key,)).fetchone()
    return {n: (t, p) for n, t, p in json.loads(zlib.decompress(r[0]))} if r else {}


def todo(c, now):
    return [k for k, in c.execute("select page from page where model<>? and model not like 'hand%' order by conf", (now + "++",))]


def heat():
    """-> (how busy the card is, how hot)"""
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10,
                           creationflags=QUIET).stdout.split(",")
        return int(o[0]), int(o[1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0, 0


def others(look=lambda: heat()[0], nap=time.sleep):
    """Waits while another program works on the graphics card: two at once have cut this computer's power. Called when this one is at rest.
    -> how many times it had to wait"""
    n = 0
    while look() > 25:
        n += 1
        nap(6)
    return n


def main(most=10 ** 9):
    os.environ["READER_BACKGROUND"] = "1"                            # questions and new pages go first
    import shutil
    import torch
    from . import together, wider
    from .core import open_reader
    from .harvest import page_crops
    torch.set_num_threads(3)
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(.3)               # other programs live on the same card
    if not together.ready():
        sys.exit("Both readers and models/mine/together.json are needed.")
    STOP.unlink(missing_ok=True)
    rec, c, b, t, n, bad = open_reader(), index.connect(), before(), time.time(), 0, 0
    longer = 0
    now = index.stamp(rec)
    L = todo(c, now)
    print(len(L), "pages to read again", flush=True)
    for k in L[:most]:
        if STOP.exists():
            print("stopped as asked", flush=True)
            break
        quiet.hold()
        others()
        if n % 10 == 0:
            if shutil.disk_usage(ROOT).free < 5e8:
                print("stopped: the disk is nearly full", flush=True)
                break
            while heat()[1] > 72:
                time.sleep(15)
        s = time.time()
        try:
            longer += wider.apply(k)
            ims = page_crops(k)[2]
            out = together.read(ims, 8, rec=rec)
        except (OSError, ValueError, torch.cuda.OutOfMemoryError) as e:
            torch.cuda.empty_cache()
            bad += 1
            print("skipped", k, str(e)[:120], flush=True)
            time.sleep(5)
            continue
        keep(c, b, k)
        index.save(c, rec, k, ims, out, True)
        n += 1
        if n % 50 == 0:
            print(f"{n}/{len(L)} {time.time() - t:.0f}s, skipped {bad}, lines made longer {longer}", flush=True)
        time.sleep(max(REST, .6 * (time.time() - s)))               # this computer goes off when it works too hard for too long
    print("done", n, f"{time.time() - t:.0f}s, skipped {bad}", flush=True)


if __name__ == "__main__":
    main(*(int(x) for x in sys.argv[1:2]))

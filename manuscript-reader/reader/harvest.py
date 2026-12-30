"""Turn the collection into training lines.

python -m reader.harvest lines [--workers 3] [--limit N]   find every line on every page (once; resumable)
python -m reader.harvest label                             read them, match the catalogue, pack 'mine'
Run `label` again after training: a better reader matches more pages.
"""
from . import ROOT
import argparse
import json
import os
import multiprocessing as mp
import random
import threading
import time

from .catalog import records

PAGES = ROOT / "data/pages"
_cutting = threading.Lock()


def _worker(q, done):
    import torch
    torch.set_num_threads(2)
    from .core import LineFinder, crop_lines, open_page
    from .pack import small
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(.24)      # four workers fit side by side
    find = LineFinder()
    while (job := q.get()) is not None:
        key, path = job
        torch.cuda.empty_cache()
        try:
            im = open_page(path)
            blob, lines = b"", []
            try:
                seg = find(im)
            except torch.cuda.OutOfMemoryError:             # unusual shape: try again smaller
                torch.cuda.empty_cache()
                im.thumbnail((2200, 2200))
                seg = find(im)
            for c, ln in crop_lines(im, seg):
                j, w = small(c)
                lines.append(dict(o=len(blob), s=len(j), w=w, cw=c.width, base=[list(map(int, p)) for p in ln.baseline],
                                  poly=[list(map(int, p)) for p in ln.boundary]))
                blob += j
            (PAGES / f"{key}.bin").write_bytes(blob)
            half = PAGES / f"{key}.part"
            with open(half, "w", encoding="utf-8") as f:
                json.dump(dict(path=path, size=im.size, lines=lines), f)
                f.flush()
                os.fsync(f.fileno())
            half.replace(PAGES / f"{key}.json")                 # whole or not at all
            done.put((key, len(lines), None))
        except Exception as e:
            done.put((key, 0, f"{type(e).__name__}: {e}"[:160]))


def key_of(r, i):
    return r["id"] if i == 0 else f"{r['id']}__{i}"


def find_lines(workers, limit):
    PAGES.mkdir(parents=True, exist_ok=True)
    jobs = [(key_of(r, i), f, bool(r["opening"])) for r in records() for i, f in enumerate(r["files"])]
    random.Random(0).shuffle(jobs)
    jobs.sort(key=lambda j: not j[2])                       # pages with known text first
    jobs = [j[:2] for j in jobs if not (PAGES / f"{j[0]}.json").exists()][:limit]
    q, done = mp.Queue(), mp.Queue()
    for j in jobs + [None] * workers:
        q.put(j)
    ps = [mp.Process(target=_worker, args=(q, done), daemon=True) for _ in range(workers)]
    [p.start() for p in ps]
    t, lines, bad = time.time(), 0, []
    for n in range(1, len(jobs) + 1):
        while True:
            try:
                k, c, e = done.get(timeout=30)
                break
            except Exception:
                if not any(p.is_alive() for p in ps):
                    raise SystemExit("all workers stopped")
        lines += c
        if e:
            bad.append((k, e))
        if n % 50 == 0 or n == len(jobs):
            r = (time.time() - t) / n
            print(f"{n}/{len(jobs)} pages  {lines} lines  {r:.2f}s/page  {r * (len(jobs) - n) / 60:.0f} min left  failed {len(bad)} {bad[-1:]}", flush=True)


def page_lines(key):
    """Where the lines of a page are, without their pictures"""
    return json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8"))


def cut_again(key):
    """The pictures of the lines, made from the photo and the known places. A copy without the .bin files (tools/cloud.py) needs this once a page."""
    from kraken.containers import BaselineLine, Segmentation
    from PIL import Image
    from . import here
    from .core import crop_lines, open_page
    from .pack import small
    d, blob = page_lines(key), b""
    im = open_page(here(d["path"]))
    W, H = d["size"]
    if im.size != (W, H):
        im = im.resize((W, H))
    for l in d["lines"]:
        got = crop_lines(im, Segmentation(type="baselines", imagename="", text_direction="horizontal-rl", script_detection=False, regions={}, line_orders=[],
                                          lines=[BaselineLine(id="l", baseline=[tuple(p) for p in l["base"]], boundary=[tuple(p) for p in l["poly"]])]))
        c = got[0][0] if got else Image.new("L", (max(8, l["cw"]), 48), 255)
        j, w = small(c)
        l.update(o=len(blob), s=len(j), w=w, cw=c.width)
        blob += j
    # the .bin comes last: once it is there, the two belong together
    for name, data in ((f"{key}.json", json.dumps(d).encode()), (f"{key}.bin", blob)):
        t = PAGES / f"{name}.{os.getpid()}.{threading.get_ident()}"
        t.write_bytes(data)
        t.replace(PAGES / name)
    return d


def pictures(key):
    """All line pictures of a page in one piece"""
    if not (PAGES / f"{key}.bin").exists():
        with _cutting:
            if not (PAGES / f"{key}.bin").exists():
                cut_again(key)
    return (PAGES / f"{key}.bin").read_bytes()


def page_crops(key):
    import io
    from PIL import Image
    b = pictures(key)
    d = page_lines(key)
    raw = [b[l["o"]:l["o"] + l["s"]] for l in d["lines"]]
    return d, raw, [Image.open(io.BytesIO(x)).convert("L") for x in raw]


def label():
    import io
    import numpy as np
    from .align import label_lines, span
    from .text import visual
    from .train import target
    from .core import open_reader, dump
    from .pack import Packer
    rec, p = open_reader(), Packer("mine")
    stat, tests, t = dict(pages=0, matched=0, lines=0), [], time.time()
    by = {}
    for r in records():
        if not r["opening"] or not r["files"] or not (PAGES / f"{r['id']}.json").exists():
            continue
        _, raw, ims = page_crops(r["id"])
        if not ims:
            continue
        lps = rec.log_probs(ims, bs=24)
        out = [rec.decode(lp) for lp in lps]
        stat["pages"] += 1
        hit = False
        for part in r["opening"]:
            err, lab = label_lines(part, out)
            if r["split"] != "train":
                tests.append(dict(id=r["id"], split=r["split"], script=r["script"], err=err, n=len(part)))
            for ln, text, lo, hi, e in lab:
                im, chars, lp = ims[ln], out[ln][2], lps[ln].numpy()
                y = [rec.codec.c2l[c][0] for c in visual(target(text)) if c in rec.codec.c2l]
                at = span(lp, y, chars) if 2 * len(y) < 2 * len(lp) else None
                if at is None:
                    continue
                T = (im.width + 32) / len(lp)
                left = 0 if at[0] <= 0 else at[0] * T - 16
                right = im.width if at[1] >= len(lp) else at[1] * T - 16
                left, right = max(0, int(left)), min(im.width, int(right))
                if right - left < 40:
                    continue
                f = io.BytesIO()
                im.crop((left, 0, right, im.height)).save(f, "JPEG", quality=90)
                p.add(f.getvalue(), right - left, text, r["split"], script=r["script"], page=r["id"], line=ln, err=round(e, 3))
                hit = True
        stat["matched"] += hit
        by.setdefault(str(r["script"]), []).append(hit)
        if stat["pages"] % 500 == 0:
            print(stat["pages"], "pages", stat["matched"], "matched", p.n, "lines", f"{time.time() - t:.0f}s", flush=True)
    stat["lines"] = p.n
    p.close()
    w = {s: float(np.average([x["err"] for x in tests if x["split"] == s], weights=[x["n"] for x in tests if x["split"] == s]))
         for s in ("val", "test") if any(x["split"] == s for x in tests)}
    stat.update(model=rec.name, whole_passage_error=w, matched_by_script={k: f"{sum(v)}/{len(v)}" for k, v in by.items()})
    print(json.dumps(stat, ensure_ascii=False, indent=1))
    dump(dict(stat=stat, tests=tests), ROOT / "runs" / f"label-{time.strftime('%Y%m%d-%H%M%S')}.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["lines", "label"])
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    find_lines(a.workers, a.limit) if a.what == "lines" else label()

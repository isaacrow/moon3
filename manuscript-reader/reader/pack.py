"""Pack line images + texts into one fast file per source.

python -m reader.pack muharaf|arams|openiti     public sets, straight from their zips
"""
from . import ROOT
import csv
import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .text import clean

PACK = ROOT / "data/packed"
H = 120
SETS = {"muharaf": "Muharaf", "arams": "AraMs-28k-HTR", "openiti": "OpenITI-Makhzan_Metadata_2026-1-2"}
_z = None


class Packer:
    """Writes <name>.bin (JPEGs back to back) and <name>.jsonl (offset, size, width, text, split, ...)."""

    def __init__(self, name):
        PACK.mkdir(parents=True, exist_ok=True)
        self.name, self.n = name, 0
        self.b = open(PACK / f"{name}.bin.part", "wb")
        self.j = open(PACK / f"{name}.jsonl.part", "w", encoding="utf-8")

    def add(self, jpg, width, text, split, **extra):
        self.j.write(json.dumps(dict(o=self.b.tell(), s=len(jpg), w=width, t=text, split=split, **extra),
                                ensure_ascii=False) + "\n")
        self.b.write(jpg)
        self.n += 1

    def close(self):
        self.b.close(), self.j.close()
        for x in ("bin", "jsonl"):
            (PACK / f"{self.name}.{x}.part").replace(PACK / f"{self.name}.{x}")


def small(im):
    im = im.convert("L")
    w = max(8, round(im.width * H / im.height))
    im = im.resize((min(w, 4000), H), Image.LANCZOS)
    f = io.BytesIO()
    im.save(f, "JPEG", quality=88)
    return f.getvalue(), im.width


def _open(zp):
    global _z
    Image.MAX_IMAGE_PIXELS = 300_000_000
    _z = zipfile.ZipFile(zp)


def _line(job):
    name, text, split = job
    try:
        im = Image.open(io.BytesIO(_z.read(name)))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
        return [(*small(im), text, split, {})]
    except Exception as e:
        return [(None, name, repr(e), split, {})]


def _points(v):
    n = [float(x) for x in v.replace(",", " ").split()]
    return list(zip(n[::2], n[1::2]))


def _page(job):
    name, rows, split = job
    out = []
    try:
        im = Image.open(io.BytesIO(_z.read(name))).convert("L")
    except Exception as e:
        return [(None, name, repr(e), split, {})]
    for r in rows:
        try:
            pts = _points(r["polygon"])
            x0, y0 = max(0, int(min(p[0] for p in pts))), max(0, int(min(p[1] for p in pts)))
            x1, y1 = min(im.width, int(max(p[0] for p in pts)) + 1), min(im.height, int(max(p[1] for p in pts)) + 1)
            if x1 - x0 < 24 or y1 - y0 < 10 or y1 - y0 > 1.5 * (x1 - x0):
                continue
            c = im.crop((x0, y0, x1, y1))
            m = Image.new("L", c.size, 0)
            ImageDraw.Draw(m).polygon([(a - x0, b - y0) for a, b in pts], fill=255)
            c = Image.composite(c, Image.new("L", c.size, int(np.percentile(c, 90))), m)
            out.append((*small(c), clean(r["text"]), split, dict(script=r["script"].lower(), lang=r["lang"])))
        except Exception as e:
            out.append((None, name, repr(e), split, {}))
    return out


def main(which):
    d = ROOT / "data/public" / SETS[which]
    csv.field_size_limit(10 ** 9)
    with zipfile.ZipFile(d / "images.zip") as z:
        by_name = {"/".join(n.split("/")[-2:]): n for n in z.namelist()}
        loose = {n.split("/")[-1]: n for n in z.namelist()}
    jobs = []
    for split in ("train", "val", "test"):
        rows = list(csv.DictReader(open(d / f"{split}.csv", encoding="utf-8-sig", newline="")))
        if which == "openiti":
            pages = {}
            for r in rows:
                pages.setdefault(r["image_file"], []).append(r)
            jobs += [(loose[k.split("/")[-1]], v, split) for k, v in pages.items() if k.split("/")[-1] in loose]
        else:
            jobs += [(by_name[f"{split}/{r['image_path']}"], clean(r["text"]), split) for r in rows
                     if clean(r["text"]) and f"{split}/{r['image_path']}" in by_name]
    p, bad = Packer(which), []
    with ProcessPoolExecutor(3, initializer=_open, initargs=(d / "images.zip",)) as ex:
        for res in ex.map(_page if which == "openiti" else _line, jobs, chunksize=4 if which == "openiti" else 64):
            for jpg, w, text, split, extra in res:
                if jpg is None:
                    bad.append((w, text))
                else:
                    p.add(jpg, w, text, split, **extra)
    p.close()
    print(which, "jobs", len(jobs), "lines", p.n, "failed", len(bad), bad[:3])


if __name__ == "__main__":
    main(sys.argv[1])

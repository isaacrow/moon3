"""Transcribed pages from anywhere (Transkribus, eScriptorium, kraken): a zip or folder of pictures with PAGE or ALTO files.

python -m reader.lessons hpmd|agapet        the public sets
python -m reader.lessons add file.zip       your own; joins data/packed/lessons
"""
from . import ROOT
import hashlib
import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .pack import PACK, Packer, small
from .text import clean

PICS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp")
SETS = {"hpmd": ["data/public/hpmd/hpmd.zip"], "agapet": ["data/public/agapet/*.zip"]}
_z = {}


def points(v):
    n = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", v or "")]
    return [(int(a), int(b)) for a, b in zip(n[::2], n[1::2])]


def parse(xml):
    """-> (picture name, (width, height) as the file states it, [(baseline, outline, text)])"""
    if b"<!DOCTYPE" in xml[:2000] or b"<!ENTITY" in xml[:2000]:
        raise ValueError("This file declares its own entities; it was left out.")
    r = ET.fromstring(xml)
    for e in r.iter():
        e.tag = e.tag.split("}")[-1]
    out = []
    if r.tag == "PcGts":
        pg = r.find(".//Page")
        name, size = pg.get("imageFilename", ""), (float(pg.get("imageWidth") or 0), float(pg.get("imageHeight") or 0))
        for l in r.iter("TextLine"):
            t = [u.text for te in l.findall("TextEquiv") for u in te.findall("Unicode")]
            c, b = l.find("Coords"), [points(x.get("points")) for x in l.findall("Baseline")]
            out.append((b[-1] if b else [], points(c.get("points")) if c is not None else [], clean(t[0]) if t else ""))
    elif r.tag == "alto":
        f, pg = r.find(".//fileName"), r.find(".//Page")
        name, size = (f.text or "") if f is not None else "", (float(pg.get("WIDTH") or 0), float(pg.get("HEIGHT") or 0))
        for l in r.iter("TextLine"):
            p = l.find("./Shape/Polygon")
            box = [float(l.get(k) or 0) for k in ("HPOS", "VPOS", "WIDTH", "HEIGHT")]
            poly = points(p.get("POINTS")) if p is not None else [(int(box[0] + a * box[2]), int(box[1] + b * box[3])) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
            out.append((points(l.get("BASELINE")) if " " in (l.get("BASELINE") or "").strip() else [], poly, clean(" ".join(s.get("CONTENT", "") for s in l.iter("String")))))
    else:
        raise ValueError("Not a PAGE or ALTO file")
    return name.replace("\\", "/").split("/")[-1], size, out


def pairs(zp):
    """[(xml entry, picture entry)]"""
    with zipfile.ZipFile(zp) as z:
        N = [n for n in z.namelist() if "__MACOSX" not in n and not n.endswith("/")]
        pics = {}
        for n in N:
            if n.lower().endswith(PICS):
                pics[n.rsplit("/", 1)[-1]] = n
                pics.setdefault(Path(n).stem, n)
        out = []
        for n in N:
            if n.lower().endswith(".xml") and not n.lower().endswith("mets.xml") and z.getinfo(n).file_size < 40_000_000:
                try:
                    name = parse(z.read(n))[0]
                except Exception:
                    continue
                got = pics.get(name) or pics.get(Path(name).stem) or pics.get(Path(n).stem)
                if got:
                    out.append((n, got))
    return out


def page(job):
    """The lines of one page, straightened the way the reader sees every line."""
    zp, xml, pic, split = job
    from PIL import Image, ImageOps
    from kraken.containers import BaselineLine, Segmentation
    from .core import crop_lines
    Image.MAX_IMAGE_PIXELS = 300_000_000
    z = _z.get(zp) or _z.setdefault(zp, zipfile.ZipFile(zp))
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(z.read(pic)))).convert("RGB")
        _, (w, h), L = parse(z.read(xml))
    except Exception as e:
        return [(None, repr(e), pic, split, "")]
    kx, ky = (im.width / w if w else 1), (im.height / h if h else 1)
    if max(im.size) > 4000:                                          # faster, and as sharp as the reader needs
        s = 4000 / max(im.size)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        kx, ky = kx * s, ky * s
    out = []
    inside = lambda P: [(min(im.width - 1, max(0, round(x * kx))), min(im.height - 1, max(0, round(y * ky)))) for x, y in P]
    for n, (base, poly, text) in enumerate(L):
        if not text or len(poly) < 3:
            continue
        P = inside(poly)
        x0, x1, y0, y1 = min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P)
        B = sorted(inside(base)) if len(base) > 1 else [(x0, round(y0 + .68 * (y1 - y0))), (x1, round(y0 + .68 * (y1 - y0)))]
        if x1 - x0 < 24 or y1 - y0 < 10 or y1 - y0 > 1.5 * (x1 - x0):
            continue
        ln = BaselineLine(id=str(n), baseline=B, boundary=P)
        seg = Segmentation(type="baselines", imagename="", text_direction="horizontal-rl", script_detection=False, lines=[ln], regions={}, line_orders=[])
        for c, _ in crop_lines(im, seg):
            out.append((*small(c), text, split, Path(xml).stem))
    return out


def split_for(name, path):
    p = path.lower()
    if "/test/" in p:
        return "test"
    h = int(hashlib.md5(f"{name}{path}".encode()).hexdigest(), 16) % 100
    return "val" if h < 8 else "test" if h < 16 and "/train/" not in p else "train"


def make(name, zips, all_train=False):
    jobs = [(str(z), x, p, "train" if all_train else split_for(name, x)) for z in zips for x, p in pairs(z)]
    k, bad, n = Packer(name), [], {}
    with ProcessPoolExecutor(min(4, max(1, len(jobs)))) as ex:
        for res in ex.map(page, jobs, chunksize=2):
            for j, w, t, s, g in res:
                if j is None:
                    bad.append((t, w))
                else:
                    k.add(j, w, t, s, set=name, leaf=g)
                    n[s] = n.get(s, 0) + 1
    k.close()
    print(name, "pages", len(jobs), "lines", k.n, n, "failed", len(bad), bad[:2], flush=True)
    return len(jobs), k.n


OWN = ROOT / "data/lessons"


def add(zp):
    """Keep the file and pack every lesson file again (small sets: seconds)."""
    if not pairs(zp):
        raise ValueError("No pages were found in that zip. It needs pictures together with their PAGE or ALTO files, as Transkribus and eScriptorium export them.")
    return make("lessons", sorted(OWN.glob("*.zip")), True)


if __name__ == "__main__":
    if sys.argv[1] == "add":
        OWN.mkdir(parents=True, exist_ok=True)
        import shutil
        add(shutil.copy(sys.argv[2], OWN))
    else:
        make(sys.argv[1], [f for g in SETS[sys.argv[1]] for f in sorted(ROOT.glob(g))])

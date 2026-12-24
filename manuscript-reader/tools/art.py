"""Cuts headpieces, border bands and a roundel out of the collection for Create.  python tools/art.py
Each is kept as "how much darker or lighter than its own paper", so that it lies on any paper as if painted there."""
import json
import sys
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
import numpy as np
from PIL import Image
from scipy import ndimage as nd
from reader.core import open_page
from reader.harvest import PAGES

# name: (page, left, top, right, bottom, a spot of bare paper x, y), as shares of the photo
PIECES = json.loads((R / "tools/art.json").read_text())
for name, (key, x0, y0, x1, y1, px, py) in PIECES.items():
    im = open_page(json.loads((PAGES / f"{key}.json").read_text(encoding="utf-8"))["path"])
    W, H = im.size
    s = max(6, int(.006 * W))
    paper = np.median(np.asarray(im.crop((int(px * W) - s, int(py * H) - s, int(px * W) + s, int(py * H) + s)), float).reshape(-1, 3), 0)
    c = im.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
    w = 1040 if name[0] == "h" else 120 if name[0] == "r" else None
    if w:
        c = c.resize((w, round(c.height * w / c.width)), Image.LANCZOS)
    a = np.clip(np.asarray(c, float) / paper * 190, 0, 255)
    e = 7
    if name[0] == "h":                                               # soft at the rim
        m = np.minimum.outer(np.minimum(np.arange(a.shape[0]), np.arange(a.shape[0])[::-1]), np.full(a.shape[1], 99)).astype(float)
        m = np.minimum(m, np.minimum(np.arange(a.shape[1]), np.arange(a.shape[1])[::-1])[None])
        m = np.clip(m / e, 0, 1)[..., None]
        a = a * m + 190 * (1 - m)
    if name[0] == "r":
        yy, xx = np.mgrid[:a.shape[0], :a.shape[1]]
        q = np.clip((1 - np.hypot(yy / a.shape[0] * 2 - 1, xx / a.shape[1] * 2 - 1)) * 12, 0, 1)[..., None]
        a = a * q + 190 * (1 - q)
    Image.fromarray(a.astype(np.uint8)).save(R / f"app/art/{name}.jpg", quality=90)
    t = Image.fromarray(a.astype(np.uint8))
    s = min(t.size)
    t = t.crop((0, 0, s, s)) if name[0] == "b" else t
    t.thumbnail((190, 190))
    t.save(R / f"app/art/{name}_s.jpg", quality=85)
    print(name, a.shape, paper.round())

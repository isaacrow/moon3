"""Pack AMIDDA's manuscript lines (its Muharaf and KHATT copies are left out: they overlap other sets)."""
import glob
import io
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pyarrow.parquet as pq
from PIL import Image
from scipy import ndimage as nd

from . import ROOT
from .pack import Packer, small
from .text import clean


def tidy(im):
    """Black corners become paper; a tilted strip is levelled column by column."""
    a = np.asarray(im.convert("L"))
    black = a <= 6
    out = np.zeros_like(black)
    for flip in (slice(None), slice(None, None, -1)):              # runs of black hanging from the top, then the bottom edge
        run = np.logical_and.accumulate(black[flip], 0).sum(0)
        for side in (slice(None), slice(None, None, -1)):           # unbroken along the edge from a corner
            r = run[side]
            n = len(r) if r.all() else int(np.argmin(r > 0))
            r = np.where(np.arange(len(r)) < n, r, 0)
            r = nd.minimum_filter1d(nd.maximum_filter1d(np.minimum(r, nd.median_filter(r, 15)), 5), 5) if n > 15 else r
            out[flip] |= np.arange(a.shape[0])[:, None] < r[side][None]
    side = black.mean(0) > .97
    out |= side[None]
    if out.mean() < .01:
        return im
    ok = ~nd.binary_dilation(out, iterations=2)
    cols = np.flatnonzero(ok.sum(0) > 4)
    if len(cols) < 20:
        return im
    fill = np.uint8(np.percentile(a[ok], 80))
    a = np.where(ok, a, fill)
    top = ok.argmax(0)[cols]
    bot = a.shape[0] - ok[::-1].argmax(0)[cols]
    k, c = np.polyfit(cols, (top + bot) / 2, 1)
    tall = int(np.percentile(bot - top, 90)) + 4
    x = np.arange(a.shape[1])
    y = np.arange(tall)[:, None] + np.round(k * x + c - tall / 2).astype(int)[None]
    good = (y >= 0) & (y < a.shape[0])
    return Image.fromarray(np.where(good, a[y.clip(0, a.shape[0] - 1), x[None]], fill).astype(np.uint8))


def shard(job):
    path, group, split = job
    t = pq.ParquetFile(path).read_row_group(group)
    cols = t.column_names
    tc = next(c for c in ("text", "transcription", "sentence", "label") if c in cols)
    out = []
    for r in t.to_pylist():
        if r["dataset"] in ("muharaf", "khatt"):
            continue
        try:
            im = Image.open(io.BytesIO(r["image"]["bytes"]))
            if im.width >= 24 and im.height >= 8 and clean(r[tc]):
                out.append((*small(tidy(im)), clean(r[tc]), split, r["dataset"]))
        except Exception as e:
            out.append((None, 0, repr(e), split, r["dataset"]))
    return out


if __name__ == "__main__":
    jobs = [(f, g, {"tr": "train", "va": "val", "te": "test"}[f.replace("\\", "/").split("/")[-1][:2]])
            for f in sorted(glob.glob(str(ROOT / "data/public/AMIDDA/*.parquet"))) for g in range(pq.ParquetFile(f).num_row_groups)]
    p, bad, n = Packer("amidda"), 0, {}
    with ProcessPoolExecutor(5) as ex:
        for res in ex.map(shard, jobs):
            for j, w, t, s, d in res:
                if j is None:
                    bad += 1
                else:
                    p.add(j, w, t, s, set=d)
                    n[(d, s)] = n.get((d, s), 0) + 1
    p.close()
    print("amidda", p.n, "failed", bad, n)

"""Read a few pages and compare with the catalogue. python -m reader.quicktest [n]"""
import sys, time, random
from .core import *
from .catalog import records
from .align import label_lines
n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
rs = [r for r in records() if r["opening"] and r["files"]]
random.Random(1).shuffle(rs)
print("usable pages with opening text:", len(rs))
f, rec = LineFinder(), Recognizer()
print("model", rec.name, "spec", rec.net.user_metadata["vgsl"][:60], "height", rec.height, "codec", "".join(sorted(rec.codec.c2l)))
for r in rs[:n]:
    t = time.time(); im = open_page(r["files"][0]); a = time.time(); s = f(im); b = time.time()
    cl = crop_lines(im, s); c = time.time(); out = rec.read([x for x, _ in cl]); d = time.time()
    print(f"\n== {r['id']} {im.size} {r['script']} lines found {len(cl)} catalogue {r['lines']}  open {a-t:.1f} find {b-a:.1f} crop {c-b:.1f} read {d-c:.1f}s")
    for o in out[:3]: print("   read:", o[0], f"({o[1]:.2f})")
    for p in r["opening"][:2]:
        pg, L = label_lines(p, out)
        print(f"   catalogue: {p}\n   match error {pg:.2f}; labelled lines {len(L)}")
        for ln, lab, lo, hi, e in L: print(f"      line {ln} [{e:.2f}] {lab}")

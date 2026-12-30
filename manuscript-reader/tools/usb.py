"""Packs a ready folder (tools/pack.py) into a few big files on a USB drive, where thousands of small ones would take a day.
python tools/usb.py "D:\\Moon Manuscripts" E:      writes E:\\Moon Files\\*.tar, list.json, unpack.py, and the one-click file
python tools/usb.py --check E:                      reads every part back and compares it"""
import hashlib
import json
import os
import shutil
import sys
import tarfile
import time
from pathlib import Path

SKIP, PART = {"__pycache__", "torchinductor_unknown_user", "NVIDIA", "tmp", "runs"}, 4 * 1024 ** 3
START = "START MOON on this PC.bat"


class Out:
    """Writes in big steps and sums as it goes"""
    def __init__(self, path):
        self.f, self.h, self.b, self.n = open(path, "wb", buffering=0), hashlib.blake2b(), bytearray(), 0

    def write(self, d):
        self.b += d
        if len(self.b) >= 1 << 24:
            self.flush()
        return len(d)

    def flush(self):
        self.h.update(self.b)
        self.n += self.f.write(self.b)
        self.b = bytearray()

    def close(self):
        self.flush()
        os.fsync(self.f.fileno())
        self.f.close()


def parts(src):
    """[[file, ...]]: Python alone first, because it unpacks the rest"""
    py, rest = [], []
    for at, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for f in sorted(files):
            p = Path(at) / f
            r = p.relative_to(src)
            (py if r.parts[0] == "python" and "site-packages" not in r.parts else rest).append((p, r.as_posix(), p.stat().st_size))
    out, size = [py, []], 0
    for x in rest:
        if size and size + x[2] > PART:
            out.append([])
            size = 0
        out[-1].append(x)
        size += x[2]
    return out


def write(src, drive):
    to = Path(drive + "\\") / "Moon Files"
    to.mkdir(exist_ok=True)
    P, L = parts(src), to / "list.json"
    total, done, t = sum(x[2] for p in P for x in p), 0, time.time()
    known = json.loads(L.read_text())["parts"] if L.exists() else {}
    free = shutil.disk_usage(to).free + sum((to / n).stat().st_size for n in known if (to / n).exists())
    if total * 1.01 + 2e8 > free:
        sys.exit(f"Not enough room: {total / 1e9:.0f} GB is needed.")
    print(f"{sum(map(len, P)):,} files, {total / 1e9:.1f} GB in {len(P)} parts", flush=True)
    for i, p in enumerate(P):
        n, size = f"moon-{i:02}.tar", sum(x[2] for x in p)
        what = hashlib.blake2b(json.dumps([(r, s, int(f.stat().st_mtime)) for f, r, s in p]).encode()).hexdigest()
        if known.get(n, {}).get("what") != what or not (to / n).exists() or (to / n).stat().st_size != known[n]["size"]:
            o = Out(to / n)
            with tarfile.open(fileobj=o, mode="w|", format=tarfile.PAX_FORMAT, bufsize=1 << 20) as T:
                for f, r, _ in p:
                    T.add(f, r, recursive=False)
            o.close()
            known[n] = dict(size=o.n, sum=o.h.hexdigest(), what=what, files=len(p))
            L.write_text(json.dumps(dict(parts={k: v for k, v in known.items() if int(k[5:7]) < len(P)}, total=total)))
        done += size
        print(f"{n}  {100 * done / total:.0f}%  {(time.time() - t) / 60:.0f} min", flush=True)
    here = Path(__file__).resolve()
    shutil.copy2(here.with_name("unpack.py"), to / "unpack.py")
    shutil.copy2(here.parents[1] / START, Path(drive + "\\") / START)


def check(drive):
    to = Path(drive + "\\") / "Moon Files"
    bad = []
    for n, v in json.loads((to / "list.json").read_text())["parts"].items():
        h = hashlib.blake2b()
        with open(to / n, "rb", buffering=0) as f:
            while d := f.read(1 << 24):
                h.update(d)
        ok = h.hexdigest() == v["sum"]
        print(n, "right" if ok else "WRONG", flush=True)
        bad += [] if ok else [n]
    sys.exit(f"Damaged: {bad}" if bad else 0)


if __name__ == "__main__":
    check(sys.argv[2]) if sys.argv[1] == "--check" else write(Path(sys.argv[1]), sys.argv[2])

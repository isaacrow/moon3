"""Unpacks the big files of the USB drive into a folder: python unpack.py FROM TO. Run again, it goes on from where it stopped."""
import hashlib
import json
import sys
import tarfile
import time
from pathlib import Path


class In:
    def __init__(self, path):
        self.f, self.h, self.n = open(path, "rb", buffering=0), hashlib.blake2b(), 0

    def read(self, n=-1):
        d = self.f.read(n)
        self.h.update(d)
        self.n += len(d)
        return d


def main(src, to):
    src, to = Path(src), Path(to)
    P, t, done = json.loads((src / "list.json").read_text())["parts"], time.time(), 0
    total = sum(v["size"] for v in P.values())
    marks = to / "unpacked"
    marks.mkdir(parents=True, exist_ok=True)
    for n, v in P.items():
        if not (marks / n).exists():
            f, last = In(src / n), 0
            with tarfile.open(fileobj=f, mode="r|", bufsize=1 << 20) as T:
                for m in T:
                    if n != "moon-00.tar":                           # that one holds the Python running now, already in place
                        T.extract(m, to, filter="data")
                    if time.time() - last > 1:
                        last = time.time()
                        print(f"\r   {100 * (done + f.n) / total:3.0f}%   {(time.time() - t) / 60:.0f} min ", end="", flush=True)
            while f.read(1 << 24):
                pass
            f.f.close()
            if f.h.hexdigest() != v["sum"]:
                sys.exit(f"\n   {n} on the USB drive is damaged. Copy it to the drive again.")
            (marks / n).write_text(v["sum"])
        done += v["size"]
    (to / "tmp").mkdir(exist_ok=True)
    (to / "runs").mkdir(exist_ok=True)
    (to / "installed.ok").write_text("done")
    print("\r   100%                    ")


if __name__ == "__main__":
    main(*sys.argv[1:3])

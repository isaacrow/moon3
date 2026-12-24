"""Fetch one big file in pieces, going on where it stopped, and prove its fingerprint.   python tools/fetch.py URL FILE SHA256 [connections]"""
import hashlib, os, sys, threading, time, urllib.request as U
from concurrent.futures import ThreadPoolExecutor
url, out, want, k = sys.argv[1], sys.argv[2], sys.argv[3], int((sys.argv + ["8"])[4])
H = {"User-Agent": "Mozilla/5.0"}
size = int(U.urlopen(U.Request(url, headers=dict(H, Range="bytes=0-0")), timeout=60).headers["Content-Range"].split("/")[1])
S, part, side = 32 << 20, out + ".part", out + ".have"
n = -(-size // S)
have = {int(x) for x in open(side, errors="replace").read().split() if x.isdigit()} if os.path.exists(side) and os.path.exists(part) else set()
if not os.path.exists(part):
    open(part, "wb").truncate(size)
lock, t0, start = threading.Lock(), time.time(), len(have)


def one(i):
    if i in have:
        return
    a, b = i * S, min(size, (i + 1) * S)
    at = a
    for turn in range(200):
        try:
            with U.urlopen(U.Request(url, headers=dict(H, Range=f"bytes={at}-{b - 1}")), timeout=40) as r, open(part, "r+b") as f:
                if r.status != 206:
                    raise OSError("no range")
                f.seek(at)
                while x := r.read(1 << 18):
                    f.write(x)
                    at += len(x)
                f.flush()
                os.fsync(f.fileno())
            if at >= b:
                break
        except OSError:
            time.sleep(min(20, 1 + turn))
    if at < b:
        raise SystemExit(f"piece {i} failed")
    with lock:
        have.add(i)
        with open(side + "2", "w") as g:                             # survives a sudden shutdown
            g.write(" ".join(map(str, have)))
            g.flush()
            os.fsync(g.fileno())
        os.replace(side + "2", side)
        v = (len(have) - start) * S / (time.time() - t0)
        print(f"{len(have)}/{n}  {v / 1e6:.2f} MB/s  {(n - len(have)) * S / v / 60:.0f} min left", flush=True)


with ThreadPoolExecutor(k) as ex:
    list(ex.map(one, range(n)))
h = hashlib.sha256()
with open(part, "rb") as f:
    while x := f.read(1 << 24):
        h.update(x)
if h.hexdigest() != want:
    sys.exit("The fingerprint is wrong: " + h.hexdigest())
os.replace(part, out)
os.remove(side)
print("done, fingerprint right")

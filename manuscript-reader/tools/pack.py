"""Puts everything the app needs into one folder that runs on another Windows PC: pictures, readings, books, the trained
reader, Python and the language models. Run it again and only what changed is copied.
python tools/pack.py E:\\Moon            (from "Copy to another PC.bat")
Left out: downloaded training sets, old copies, and what is locked to this Windows account (the Discord link)."""
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
from reader import DOCS, PICS  # noqa: E402

HOME, LOCAL = Path.home(), Path(os.environ["LOCALAPPDATA"])
OLLAMA_AT = Path(os.environ.get("OLLAMA_MODELS") or HOME / ".ollama/models")
SKIP = {"__pycache__", "public", "backups", "tmp", "runs", "pages_before", ".git", "env", "rocm_v7_1"}
ALWAYS = (".json", ".jsonl", ".pt", ".pkl", ".bin", ".npz")          # written again in place: never shared between two folders


def base_python():
    f = R / "venv/pyvenv.cfg"
    return Path(next(x.split("=", 1)[1].strip() for x in f.read_text().splitlines() if x.startswith("home"))) if f.exists() else R / "python"


def model_files(store, name):
    """The files of one model in an Ollama store"""
    import json
    m = store / "manifests/registry.ollama.ai/library" / name.replace(":", "/")
    if not m.exists():
        return []
    d = json.loads(m.read_text())
    return [m] + [store / "blobs" / x["digest"].replace(":", "-") for x in [d["config"], *d["layers"]]]


def plan(books=True, own_model=True):
    """[(from, to inside the folder)]"""
    out = []

    def tree(src, to, skip=SKIP):
        for at, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in skip]
            rel = Path(to) / Path(at).relative_to(src)
            out.extend((Path(at) / f, rel / f) for f in files)
    for d in ("app", "reader", "tools", "tests"):
        tree(R / d, d)
    out.extend((f, f.name) for f in R.iterdir() if f.is_file() and f.suffix in (".bat", ".md", ".txt"))
    for at, dirs, files in os.walk(R / "data"):
        dirs[:] = [d for d in dirs if d not in SKIP]
        out.extend((Path(at) / f, (Path(at) / f).relative_to(R)) for f in files if not f.endswith(("-wal", "-shm", ".db", ".tmp")) and f not in ("outside.json", "tunnel.yml", "cloud.key"))
    out.extend((f, f.relative_to(R)) for f in (R / "data").glob("*.db"))
    tree(R / "models", "models", SKIP | {"ollama"})
    out[:] = [x for x in out if ".resume" not in x[0].name]           # half-way saves of the training
    tree(R / "cache/hf", "cache/hf")
    tree(R / "cache/torch", "cache/torch")
    base = base_python()
    tree(base, "python", SKIP | {"site-packages", "Doc", "Scripts", "share"})
    packages = R / "venv/Lib/site-packages"
    tree(packages if packages.exists() else R / "python/Lib/site-packages", "python/Lib/site-packages", {"__pycache__"})
    sys32 = Path(os.environ["SystemRoot"]) / "System32"               # what PyTorch needs from Microsoft, for a PC that never had it
    out.extend((f, f"python/{n}") for n in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "msvcp140_atomic_wait.dll", "concrt140.dll", "vcomp140.dll") if (f := sys32 / n).exists())
    tree(PICS, "pics", {"__pycache__"})
    if books and DOCS.exists():
        tree(DOCS, "library")
    exe = next((p for p in (R / "ollama", LOCAL / "Programs/Ollama") if (p / "ollama.exe").exists()), None)
    if exe:
        out.append((exe / "ollama.exe", "ollama/ollama.exe"))
        tree(exe / "lib", "ollama/lib")
    for store, name in ((R / "models/ollama", "hy-mt3:7b"), (R / "models/ollama", "qwen2.5:7b"), (OLLAMA_AT, "qwen2.5:7b") if own_model else (R, "none")):
        out.extend((f, Path("models/ollama") / f.relative_to(store)) for f in model_files(store, name))
    cf = shutil.which("cloudflared") or next((str(p) for p in (R / "tools/cloudflared.exe", Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe")) if p.exists()), None)
    if cf:
        out.append((Path(cf if cf.lower().endswith(".exe") else cf + ".exe"), "tools/cloudflared.exe"))
    return list({str(b).lower(): (Path(a), Path(b)) for a, b in out}.values())


def put(a, b, link):
    s = a.stat()
    if b.exists() and (t := b.stat()).st_size == s.st_size and abs(t.st_mtime - s.st_mtime) < 3:
        return 0
    b.parent.mkdir(parents=True, exist_ok=True)
    if a.suffix == ".db" and a.parent == R / "data":                 # a live database is copied whole, even while the app writes to it
        b.unlink(missing_ok=True)
        with closing(sqlite3.connect(f"file:{a}?mode=ro", uri=True, timeout=60)) as x, closing(sqlite3.connect(b)) as y:
            x.backup(y)
        os.utime(b, (s.st_mtime, s.st_mtime))
        return s.st_size
    if link and a.drive.lower() == b.drive.lower() and a.suffix.lower() not in ALWAYS:
        b.unlink(missing_ok=True)
        os.link(a, b)
        return 0
    part = b.with_name(b.name + ".part")
    shutil.copy2(a, part)
    part.replace(b)
    return s.st_size


def main(to, link=False, books=True, own_model=True):
    to = Path(to).absolute()
    if to == R or R in to.parents:
        sys.exit("Choose a folder outside this one.")
    print("Looking at what to copy...", flush=True)
    P = plan(books, own_model)
    size = {a: a.stat().st_size for a, _ in P}
    need = sum(size[a] for a, b in P if not ((to / b).exists() and (to / b).stat().st_size == size[a]) and not (link and a.drive.lower() == to.drive.lower() and a.suffix.lower() not in ALWAYS and a.suffix != ".db"))
    to.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(to).free
    print(f"{len(P):,} files, {sum(size.values()) / 1e9:.1f} GB in all, {need / 1e9:.1f} GB still to copy. Free there: {free / 1e9:.1f} GB", flush=True)
    if need + 5e8 > free:
        sys.exit(f"Not enough room: {need / 1e9:.1f} GB is needed. Nothing was copied.")
    t, done, last, bad = time.time(), 0, 0, []
    for i, (a, b) in enumerate(P):
        try:
            put(a, to / b, link)
        except OSError as e:
            bad.append(f"{a}: {e}")
        done += size[a]
        if time.time() - last > 2:
            last = time.time()
            print(f"\r{100 * done / sum(size.values()):5.1f}%   {i + 1:,} of {len(P):,} files   {(time.time() - t) / 60:.0f} min ", end="", flush=True)
    for d in ("runs", "tmp"):
        (to / d).mkdir(exist_ok=True)
    print(f"\r100%   done in {(time.time() - t) / 60:.0f} min." + " " * 30)
    if bad:
        print(len(bad), "files could not be copied:", *bad[:10], sep="\n  ")
        sys.exit(1)
    print(f"Ready: {to}\nOn the other PC, open that folder and double-click  Moon.bat")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(a[0], "--link" in sys.argv, "--no-books" not in sys.argv, "--no-model" not in sys.argv)

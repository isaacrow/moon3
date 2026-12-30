"""Makes the small folder for a rented Linux machine (RunPod): code, readings, search, the trained readers and lighter
copies of the photos at the same size in pixels, so that every line stays where it is.
python tools/cloud.py "D:\\Moon Cloud"     run it again and only what changed is made again
Left out: printed books as PDF, training material, Windows programs, language models (the machine fetches them itself)
and everything private: the Discord link, the bot, the key of the cloud address."""
import io
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R), str(R / "tools")]
import pack  # noqa: E402

PICTURE = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
PRIVATE = {"outside.json", "tunnel.yml", "cloud.key"}
NEVER = ("data", "runpod")                                             # the way into the rented machine
TOP = {"app", "reader", "tools", "tests", "data", "models", "pics", "cache"}


def keep(b):
    p = b.parts
    if p[:2] == NEVER or p[0] not in TOP and p[0] != "PLAN.md" or b.name in PRIVATE or b.suffix in (".exe", ".whl"):
        return False
    if p[:2] in (("models", "ollama"), ("models", "gguf")) or p[:2] == ("data", "books") and b.name == "letters.bin":
        return False
    if p[:2] == ("data", "pages"):                                   # where the lines are, not their cut-out pictures
        return b.suffix == ".json"
    if p[:2] == ("data", "packed"):                                  # only what was corrected by hand
        return b.name.startswith("corrections") or b.name in ("mine.jsonl", "matched.jsonl")
    return True


def plan():
    return [(a, b) for a, b in pack.plan(books=False, own_model=False) if keep(b)]


def lighter(a, to):
    """The same picture in fewer bytes; the name stays, the app looks at what is inside."""
    from PIL import Image
    s = a.stat()
    if to.exists() and abs(to.stat().st_mtime - s.st_mtime) < 3:
        return to.stat().st_size
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    try:
        with Image.open(a) as i:
            exif, o = i.getexif().get(274, 1), io.BytesIO()
            if max(i.size) > 16000 or getattr(i, "n_frames", 1) > 1 and i.format != "MPO":    # MPO: a camera photo with a small preview behind it
                raise ValueError
            i.convert("RGB").save(o, "WEBP", quality=60, method=2, **({"exif": i.getexif().tobytes()} if exif != 1 else {}))
        data = o.getvalue()
    except (OSError, ValueError):
        data = None
    if data is None or len(data) > .9 * s.st_size:
        part.write_bytes(a.read_bytes())
    else:
        part.write_bytes(data)
    os.utime(part, (s.st_mtime, s.st_mtime))
    part.replace(to)
    return to.stat().st_size


def main(to):
    to = Path(to).absolute()
    if to == R or R in to.parents:
        sys.exit("Choose a folder outside this one.")
    P = plan()
    light = [(a, to / b) for a, b in P if b.parts[0] == "pics" and a.suffix.lower() in PICTURE or b.parts[:2] == ("data", "uploads") and a.suffix.lower() in PICTURE]
    did, t, size = {a for a, _ in light}, time.time(), 0
    for a, b in P:
        if a not in did:
            twin = R.parent / "Moon Manuscripts" / b                 # the folder for the USB drive has the same database: one copy on the disk is enough
            if a.suffix == ".db" and twin.exists() and twin.drive.lower() == to.drive.lower() and (twin.stat().st_size, int(twin.stat().st_mtime)) == (a.stat().st_size, int(a.stat().st_mtime)):
                a = twin
                if (to / b).exists() and not os.path.samefile(a, to / b):
                    (to / b).unlink()
                if not (to / b).exists():
                    (to / b).parent.mkdir(parents=True, exist_ok=True)
                    os.link(a, to / b)
            pack.put(a, to / b, a.drive.lower() == to.drive.lower())
            size += a.stat().st_size
    print(f"{len(P) - len(light):,} files, {size / 1e9:.1f} GB; now {len(light):,} photos", flush=True)
    import shutil
    with ThreadPoolExecutor(4) as ex:
        for n, k in enumerate(ex.map(lambda x: lighter(*x), light), 1):
            size += k
            if n % 200 == 0 or n == len(light):
                free = shutil.disk_usage(to).free
                print(f"{n:,} of {len(light):,} photos, {size / 1e9:.1f} GB, {(time.time() - t) / 60:.0f} min, free {free / 1e9:.1f} GB", flush=True)
                if free < 1.2e9:
                    os._exit(print("Stopped: the disk is nearly full.", flush=True) or 1)
    for f in (R / "cloud").iterdir():
        (to / f.name).write_bytes(f.read_bytes().replace(b"\r\n", b"\n"))
    want = {(to / b).resolve() for _, b in P} | {(to / f.name).resolve() for f in (R / "cloud").iterdir()}
    for f in [f for f in to.rglob("*") if f.is_file() and f.resolve() not in want]:
        print("not needed any more:", f.relative_to(to))
    for d in ("runs", "tmp"):
        (to / d).mkdir(exist_ok=True)
    print(f"Ready: {to}  {size / 1e9:.1f} GB", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])

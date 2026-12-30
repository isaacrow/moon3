"""Runs the app without a window and keeps it running. Windows starts this when you sign in (task "Manuscript Reader").
What the app says goes to runs/app.log. If the app is open already, this leaves it alone and waits.
"""
import os
import socket
import subprocess
import time
from pathlib import Path

ROOT, PORT = Path(__file__).resolve().parents[1], int(os.environ.get("READER_PORT", 8790))


def busy(port):
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(("127.0.0.1", port)) == 0


def python():
    return str(next(p for p in (ROOT / "python/python.exe", ROOT / "venv/Scripts/python.exe") if p.exists()))


def main(rest=5):
    try:
        only = socket.socket()                                       # one of these at a time
        only.bind(("127.0.0.1", PORT + 7))
    except OSError:
        return
    log = ROOT / "runs/app.log"
    log.parent.mkdir(exist_ok=True)
    if (ROOT / "data/together.json").exists():                       # the library and Moon open with the reader (together.py)
        with open(ROOT / "runs/together.log", "a", encoding="utf-8") as f:
            subprocess.Popen([python(), "-X", "utf8", "-u", "tools/together.py"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=f, stderr=f, creationflags=subprocess.CREATE_NO_WINDOW)
    while True:
        if busy(PORT):                                               # opened by hand; take over when that one is closed
            time.sleep(20)
            continue
        if log.exists() and log.stat().st_size > 5_000_000:
            log.replace(log.with_suffix(".old.log"))
        t = time.time()
        with open(log, "a", encoding="utf-8") as f:
            f.write(time.strftime("\n---- started %Y-%m-%d %H:%M:%S\n"))
            f.flush()
            subprocess.run([python(), "-X", "utf8", "-u", "-m", "reader.server"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=f, stderr=f, creationflags=subprocess.CREATE_NO_WINDOW)
        rest = 5 if time.time() - t > 600 else min(300, rest * 2)    # an app that falls over at once is not started over and over
        time.sleep(rest)


if __name__ == "__main__":
    main()

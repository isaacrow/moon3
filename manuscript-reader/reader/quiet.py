"""Lets the person go first. While someone asks a question, or added pages wait to be read, training puts its things
aside in ordinary memory and frees the graphics card; then it goes on where it was, and the pause does not count as its time.
"""
from . import ROOT
import json
import os
import time

WISH, FREE = ROOT / "runs/quiet.json", ROOT / "runs/quiet.free"
_c = {"put": 0.}


def please(seconds=60):
    """The graphics card is wanted for this long. Said again and again, it lasts."""
    until = time.time() + seconds
    if until - _c["put"] < 10 and _c["put"] > time.time():
        return
    try:
        t = WISH.with_suffix(f".{os.getpid()}")
        t.write_text(json.dumps(max(until, wanted())))
        t.replace(WISH)
        _c["put"] = until
    except OSError:
        pass                                                         # another thread wrote it this very moment


def wanted():
    try:
        return float(json.loads(WISH.read_text()))
    except (OSError, ValueError, TypeError):
        return 0.


def free():
    """Training has let go of the card and still keeps away from it."""
    try:
        return time.time() - FREE.stat().st_mtime < 8
    except OSError:
        return False


def hold():
    """Background steps that only read call this before every batch."""
    if not os.environ.get("READER_BACKGROUND") or wanted() < time.time():
        return
    import torch
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    while wanted() > time.time():
        FREE.touch()
        time.sleep(1)
    FREE.unlink(missing_ok=True)


def aside(net, opt, more=()):
    """Called between two training steps -> seconds spent waiting. more: dicts of tensors that go along."""
    if wanted() < time.time():
        return 0.
    import torch
    t, dev = time.time(), next(net.parameters()).device

    def move(to):
        net.to(to)
        for s in opt.state.values():
            for k, v in s.items():
                if torch.is_tensor(v) and v.dim():
                    s[k] = v.to(to)
        for d in more:
            for k, v in d.items():
                d[k] = v.to(to)
    move("cpu")
    if dev.type == "cuda":
        torch.cuda.empty_cache()
    print(f"{time.strftime('%H:%M:%S')} stepping aside", flush=True)
    while wanted() > time.time():
        FREE.touch()
        time.sleep(1)
    FREE.unlink(missing_ok=True)
    for _ in range(60):
        try:
            move(dev)
            break
        except torch.cuda.OutOfMemoryError:                         # the others are still packing up
            move("cpu")
            torch.cuda.empty_cache()
            time.sleep(5)
    print(f"{time.strftime('%H:%M:%S')} going on after {time.time() - t:.0f}s", flush=True)
    return time.time() - t

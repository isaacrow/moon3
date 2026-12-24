"""Files that were added: made into pages, then read, one after another, with honest progress.

A job counts steps that are really finished. The time left comes from how long pages took on this computer,
first from earlier files (cache/pace.json), then from the file itself.
"""
from . import ROOT
import json
import threading
import time

PACE = ROOT / "cache/pace.json"
JOBS, _lock, _wake = [], threading.RLock(), threading.Event()
_pace = {"make": .35, "read": 4.0}                                   # seconds per page
try:
    _pace.update({k: float(v) for k, v in json.loads(PACE.read_text()).items() if k in _pace and 0 < float(v) < 600})
except (OSError, ValueError, AttributeError, TypeError):
    pass
_n = 0
_hands = {}                                                          # what the server lends: read(key)


def add(name, total, make, kind="picture", keys=None, done=(), late=False):
    """make: yields the key of each page as it is made. keys: pages made earlier that only need reading.
    done: pages of this file that are read already. late: gives way to files added now."""
    global _n
    with _lock:
        _n += 1
        j = dict(id=f"{int(time.time())}-{_n}", name=name, kind=kind, total=total, made=len(done) + len(keys or []), read=len(done), keys=[*done, *(keys or [])], state="waiting", old=len(done) + len(keys or []), late=late,
                 error=None, failed=0, at=time.time(), step=None, _make=make, _stop=False)
        JOBS.append(j)
        for old in [x for x in JOBS if x["state"] in ("done", "stopped", "failed")][:-40]:
            JOBS.remove(old)
        if _hands and not any(t.name == "intake" for t in threading.enumerate()):
            threading.Thread(target=work, name="intake", daemon=True).start()
    _wake.set()
    return j


def turn(j):
    """New files in the order they came; then the backlog, short files first."""
    return j["late"], j["total"] - j["read"] if j["late"] else 0


def left(j):
    """Seconds this job still needs by itself."""
    if j["state"] in ("done", "stopped", "failed"):
        return 0
    s = (j["total"] - j["made"]) * _pace["make"] + (j["total"] - j["read"]) * _pace["read"]
    return max(1, s - (time.time() - j["step"] if j["step"] else 0))


def show():
    out, ahead = [], 0
    with _lock:
        for j in sorted(JOBS, key=lambda j: (j["state"] == "waiting", *turn(j))):
            mine = left(j)
            whole = max(1e-6, (j["total"] - j["old"]) * _pace["make"] + j["total"] * _pace["read"])
            part = ((j["made"] - j["old"]) * _pace["make"] + j["read"] * _pace["read"]) / whole
            if j["step"] and j["state"] != "waiting":               # inside the page being read, never past its end
                part += min(.9, (time.time() - j["step"]) / _pace["read" if j["state"] == "reading" else "make"]) * _pace["read" if j["state"] == "reading" else "make"] / whole
            done = j["state"] == "done"
            out.append(dict(id=j["id"], late=j["late"], name=j["name"], kind=j["kind"], state=j["state"], total=j["total"], made=j["made"], read=j["read"], failed=j["failed"], error=j["error"],
                            percent=100 if done else min(99, int(part * 100)), left=0 if not mine else round(mine + ahead), first=j["keys"][0] if j["keys"] and (j["read"] or done) else None))
            ahead += mine
    return out


def learn(kind, sec):
    _pace[kind] = _pace[kind] * .7 + min(sec, 120) * .3


def stop(i):
    with _lock:
        for j in JOBS:
            if j["id"] == i:
                j["_stop"] = True
                if j["state"] == "waiting":
                    j["state"] = "stopped"
                elif j["state"] in ("done", "stopped", "failed"):
                    JOBS.remove(j)
                return True
    return False


def one(j):
    try:
        j["state"] = "making"
        it = iter(j["_make"]() if j["_make"] else ())
        while not j["_stop"]:
            j["step"] = t = time.time()
            k = next(it, None)
            if k is None:
                break
            with _lock:
                j["keys"].append(k)
                j["made"] += 1
            learn("make", time.time() - t)
        j["state"], last = "reading", None
        if "ready" in _hands:
            _hands["ready"]()                                       # opening the reader once is not part of any page's time
        todo = j["keys"][j["read"]:]
        for i, k in enumerate(todo):
            if j["_stop"]:
                break
            if "soon" in _hands:
                _hands["soon"](todo[i:i + 6])                       # helpers start on the next pages already
            if j["late"] and any(x["state"] == "waiting" and not x["late"] for x in list(JOBS)):
                j.update(state="waiting", step=None)              # a file added just now goes first
                return
            j["step"] = t = time.time()
            try:
                _hands["read"](k)
            except Exception as e:                                  # one bad page does not stop the book
                j["failed"] += 1
                last = f"{e}" or type(e).__name__
                print("could not read", k, repr(e)[:300], flush=True)
            j["read"] += 1
            learn("read", time.time() - t)
        if j["_stop"] and "drop" in _hands:
            _hands["drop"](todo)
        j["step"] = None
        j["state"] = "stopped" if j["_stop"] else "failed" if j["failed"] and j["failed"] == j["total"] else "done"
        if j["state"] == "failed":
            j["error"] = last
    except Exception as e:
        j.update(state="failed", step=None, error=f"{e}" or type(e).__name__)
    j["_make"] = None                                               # lets go of the file
    try:
        PACE.parent.mkdir(parents=True, exist_ok=True)
        PACE.write_text(json.dumps(_pace))
    except OSError:
        pass


def work():
    while True:
        with _lock:
            j = min((x for x in JOBS if x["state"] == "waiting"), key=turn, default=None)
        if j:
            one(j)
        else:
            _wake.clear()
            _wake.wait(20)

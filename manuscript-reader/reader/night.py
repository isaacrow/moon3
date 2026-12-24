"""Learning while the computer is not in use.  python -m reader.night

1. Every manuscript with six or more confirmed lines that has new ones gets its own lesson (kept only if it helps).
2. The general reader practises for half an hour on the lines confirmed by hand among all its other lessons. The new
   reader is compared with the old one on lines neither has learnt from; the old one stays unless the new one is better.
"""
from . import ROOT, library
import json
import shutil
import sys
import time

STATE, DAY = ROOT / "data/night.json", ROOT / "data/daily.json"
ENOUGH, MINUTES = 20, 30


def state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(on=True, learnt=0)


def put(**new):
    s = dict(state(), **new)
    p = STATE.with_suffix(".part")
    p.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    p.replace(STATE)
    return s


def waiting(s=None):
    """Lines confirmed since the reader last learnt at night"""
    return max(0, len(library.corrections(whole=True)) - (s or state()).get("learnt", 0))


def due(quiet_for):
    """Is this a good moment? Between 1 and 6 in the morning, nobody at the app for half an hour, enough that is new, once a night."""
    s, t = state(), time.localtime()
    return s.get("on", True) and 1 <= t.tm_hour < 6 and quiet_for > 1800 and s.get("tried") != time.strftime("%Y-%m-%d") and waiting(s) >= ENOUGH


# ---------------------------------------------------------------- twenty lines a day
def daily(cat, n=20):
    """The same list all day: -> (lines still open, how many are done, how many in all)"""
    d = time.strftime("%Y-%m-%d")
    try:
        got = json.loads(DAY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = {}
    if got.get("day") != d or not got["lines"]:
        got = dict(day=d, lines=library.worth_checking(cat, n))
        if got["lines"]:
            p = DAY.with_suffix(".part")
            p.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
            p.replace(DAY)
    seen = set(library.corrections()) | {tuple(x) for x in (json.loads(library.SKIP.read_text()) if library.SKIP.exists() else [])}
    open_ = [x for x in got["lines"] if x["key"] in cat and (x["key"], x["n"]) not in seen]
    return open_, len(got["lines"]) - len(open_), len(got["lines"])


# ---------------------------------------------------------------- the night itself
def hands():
    from . import teach
    from .core import open_reader
    old = json.loads(teach.TAUGHT.read_text(encoding="utf-8")) if teach.TAUGHT.exists() else {}
    seen, out = set(), []
    for p in dict.fromkeys(p for p, _ in library.corrections(whole=True)):
        name, keys = teach.group(p)
        if name in seen:
            continue
        seen.add(name)
        n = min(60, len(teach.lessons(keys)))
        if n >= 6 and n > old.get(name, {}).get("lines", 0):
            try:
                out.append(teach.teach_hand(open_reader(), p, lambda e: None)["kept"])
            except (ValueError, IndexError, OSError) as e:
                print(name, e, flush=True)
    return dict(tried=len(out), better=sum(out))


def compare(new):
    """Letters wrong on this collection's kept-aside lines, old and new"""
    import random
    from .core import BEST_MODEL, open_reader
    from .train import evaluate, load
    V = {}
    for s in ("mine", "matched"):
        V[s] = load(s, "val")
        random.Random(1).shuffle(V[s])
    val = sum((v[:1500] for v in V.values()), [])
    out = []
    for f in (BEST_MODEL, new):
        r = evaluate(open_reader(f), val)
        out.append(sum(r[k] for k in V if k in r) / sum(k in r for k in V))
    return out


def main(minutes=MINUTES):
    import subprocess
    from .core import BEST_MODEL
    put(tried=time.strftime("%Y-%m-%d"))
    n = len(library.corrections(whole=True))
    res = dict(when=int(time.time()), lines=waiting(), hands=hands())
    new = BEST_MODEL.with_name("night.pt")
    for f in BEST_MODEL.parent.glob("night.resume*"):
        f.unlink()
    shutil.copy2(BEST_MODEL, new)
    big = "big" == __import__("torch").load(BEST_MODEL, map_location="cpu", weights_only=True).get("arch")
    subprocess.run([sys.executable, "-X", "utf8", "-u", "-m", "reader.train", "--minutes", str(minutes), "--lr", "1e-4", "--eval-every", "10", "--mine-share", ".6",
                    "--out", str(new), *(["--big"] if big else [])], cwd=ROOT, check=True)
    old, now = compare(new)
    res.update(before=round(old, 4), after=round(now, 4), kept=now < old - .0005)
    print(res, flush=True)
    if res["kept"]:
        shutil.copy2(BEST_MODEL, BEST_MODEL.with_name("before_night.pt"))
        new.replace(BEST_MODEL)
        from . import index
        sys.argv = ["index"]
        put(learnt=n, last=res)
        index.main()
        from . import teach
        teach.again()                                               # lessons on single hands start again from the new reader
    else:
        new.unlink()
    put(learnt=n, last=res)


if __name__ == "__main__":
    main(float(sys.argv[1]) if sys.argv[1:] else MINUTES)

"""Stops the training by a set time, just after a save.  python tools/stop_at.py 2026-12-26 09:30"""
import json, subprocess, sys, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
state, save = R / "runs/plan.state.json", R / "models/mine/big.resume"
end = time.mktime(time.strptime(" ".join(sys.argv[1:3]), "%Y-%m-%d %H:%M"))
log = open(R / "runs/stop.log", "a", encoding="utf-8", buffering=1)
say = lambda t: log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + t + "\n")
age = lambda: save.stat().st_mtime if save.exists() else 0
first = age()
say("waiting for the next save")
while state.exists() and time.time() < end and age() == first:
    time.sleep(2)
time.sleep(2)
if not state.exists():
    say("nothing to stop: the training had already ended")
elif "reader.train" not in json.loads(state.read_text())["step"]:
    say("another job is running; left alone")
else:
    r = subprocess.run([sys.executable, str(R / "tools/detached.py"), "stop", "plan"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    say(f"stopped ({r.returncode}); the last save is from {time.strftime('%H:%M:%S', time.localtime(age()))}")

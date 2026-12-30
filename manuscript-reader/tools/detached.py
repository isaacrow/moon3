"""Run a list of reader steps one after another, independent of any other window.
Progress: runs/<name>.log     Stop: python tools/detached.py stop <name>
After a crash or power cut: python tools/detached.py resume     goes on with every job that was cut off
usage: python tools/detached.py start <name> "reader.harvest label" "reader.train --minutes 60" ...
"""
import json, os, subprocess, sys, time
from pathlib import Path
R = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
QUIET = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
PY = next(p for p in (R / "python/python.exe", R / "venv/Scripts/python.exe", Path(sys.executable)) if p.exists())      # the folder's own Python works on any PC
cmd, name = sys.argv[1], (sys.argv + [""])[2]
state = R / "runs" / f"{name}.state.json"


def alive(pid):
    if not WINDOWS:
        try:
            return "python" in Path(f"/proc/{int(pid or 0)}/cmdline").read_text()
        except OSError:
            return False
    import ctypes
    k, c = ctypes.windll.kernel32, ctypes.c_ulong()
    h = k.OpenProcess(0x1000, False, int(pid or 0))
    if not h:
        return False
    k.GetExitCodeProcess(h, ctypes.byref(c))
    n = ctypes.create_unicode_buffer(500)
    k.QueryFullProcessImageNameW(h, 0, n, ctypes.byref(ctypes.c_ulong(500)))
    k.CloseHandle(h)
    return c.value == 259 and "python" in n.value.lower()


def put(**d):
    """Written whole and pushed to the disk, so that a power cut cannot leave half a file."""
    t = state.with_suffix(".part")
    with open(t, "w") as f:
        json.dump(d, f)
        f.flush()
        os.fsync(f.fileno())
    t.replace(state)


def watch():
    """Heat and power every 5 seconds; after a sudden shutdown the last lines show what it was like."""
    f = R / "runs/health.csv"
    if f.exists() and f.stat().st_size > 5e6:
        f.replace(f.with_suffix(".old.csv"))
    while True:
        r = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, creationflags=QUIET).stdout.strip()
        with open(f, "a") as h:
            h.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}, {name}, {r}\n")
            h.flush()
            os.fsync(h.fileno())
        time.sleep(5)


if cmd == "resume":
    for f in (R / "runs").glob("*.state.json"):
        s = json.loads(f.read_text())
        if alive(s["me"]):
            print(f.name, "is running")
        elif s.get("left"):
            n = f.name.split(".")[0]
            print("going on with", n)
            subprocess.run([str(PY), __file__, "start", n, *s["left"]])
        else:
            print(f.name, "has no list of steps; start it by hand")
elif cmd == "start":
    if state.exists() and alive(json.loads(state.read_text())["me"]):
        sys.exit(f"{name} is already running")
    if not WINDOWS:
        p = subprocess.Popen([str(PY), "-X", "utf8", str(R / "tools/detached.py"), "work", name, *sys.argv[3:]], cwd=R, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sys.exit(print("pid", p.pid))
    import base64
    line = subprocess.list2cmdline([str(PY), "-X", "utf8", str(R / "tools/detached.py"), "work", name, *sys.argv[3:]])
    ps = ("$s=([wmiclass]'Win32_ProcessStartup').CreateInstance();$s.ShowWindow=0;"
          f"(([wmiclass]'Win32_Process').Create('{line.replace(chr(39), chr(39)*2)}','{R}',$s)).ProcessId")
    print("pid", subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", base64.b64encode(ps.encode("utf-16le")).decode()],
                                capture_output=True, text=True).stdout.strip())
elif cmd == "work":
    log = open(R / "runs" / f"{name}.log", "a", encoding="utf-8", buffering=1)
    say = lambda t: log.write(f"### {time.strftime('%H:%M:%S')} {t}\n")
    import ctypes, threading
    threading.Thread(target=watch, daemon=True).start()
    if WINDOWS:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # the PC stays awake until this job ends
    for i, step in enumerate(sys.argv[3:], 1):
        say(f"step {i}: {step}")
        if step.startswith("wait:"):                                # another job must finish well first
            other = step[5:]
            put(me=os.getpid(), step=step, pid=0, left=sys.argv[2 + i:])
            while (R / "runs" / f"{other}.state.json").exists():        # gone only when it finished or failed; a cut-off job resumes
                time.sleep(10)
            if "ALL DONE" not in (R / "runs" / f"{other}.log").read_text(encoding="utf-8", errors="replace")[-300:]:
                say(f"FAILED: {other} did not finish")
                state.unlink(missing_ok=True)
                sys.exit(1)
            continue
        p = subprocess.Popen([str(PY), "-X", "utf8", "-u", "-W", "ignore", "-m", *step.split()], cwd=R, stdout=log, stderr=log, env=dict(os.environ, READER_BACKGROUND="1"),
                             creationflags=QUIET)
        put(me=os.getpid(), step=step, pid=p.pid, left=sys.argv[2 + i:])
        if p.wait() in (0x40010004, 0xC000013A, 0xC0000142):            # Windows is closing: not a failure, the list stays and the next start goes on
            say(f"cut off by a shutdown: {step}")
            sys.exit(0)
        if p.returncode:
            say(f"FAILED ({p.returncode}): {step}")
            state.unlink(missing_ok=True)
            sys.exit(1)
    say("ALL DONE")
    state.unlink(missing_ok=True)
elif cmd == "stop":
    s = json.loads(state.read_text())
    for pid in filter(None, (s["me"], s["pid"])):
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)])
        elif alive(pid):
            os.kill(pid, 15)
    state.unlink(missing_ok=True)

"""Manuscript reader. Every cache and temporary file stays on this drive."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
QUIET = subprocess.CREATE_NO_WINDOW if WINDOWS else 0                # creationflags: no black window


def calm():
    """Leave the processor to whoever needs it more."""
    if WINDOWS:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)
    else:
        os.nice(5)


def runs(pid):
    """Is this process still there?"""
    if not WINDOWS:
        try:
            return Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
        except (OSError, ValueError, IndexError):
            return False
    import ctypes
    k, code = ctypes.windll.kernel32, ctypes.c_ulong()
    h = k.OpenProcess(0x1000, False, int(pid))                       # query only
    if not h:
        return False
    k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return code.value == 259


for _k, _d in {"TMP": "tmp", "TEMP": "tmp", "TORCH_HOME": "cache/torch", "HF_HOME": "cache/hf",
               "XDG_CACHE_HOME": "cache", "NUMBA_CACHE_DIR": "cache/numba", "MPLCONFIGDIR": "cache/mpl"}.items():
    _p = ROOT / _d
    _p.mkdir(parents=True, exist_ok=True)
    os.environ[_k] = str(_p)

# The folder can live on any drive. data/places.json tells where things were when the data was made: {"pics": ..., "docs": ..., "root": ...}
_OWN = bool(os.environ.get("READER_OWN_FOLDER"))                     # look nowhere outside this folder (Moon.bat of a copy; tests)
try:
    _was = json.loads((ROOT / "data/places.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    _was = {}


def _now(old, own, sign="."):
    """Where a folder is: where it was, if it is still there, or inside this one"""
    return Path(old) if old and not _OWN and (Path(old) / sign).exists() else ROOT / own


PICS = _now(_was.get("pics"), "pics", "all_manuscripts.jsonl")
DOCS = _now(_was.get("docs"), "library")
_MOVED = [(o.replace("\\", "/").lower().rstrip("/") + "/", new) for o, new in ((_was.get("pics"), PICS), (_was.get("root"), ROOT), (_was.get("docs"), DOCS)) if o]


def here(path):
    s = str(path).replace("\\", "/")
    for old, new in _MOVED:
        if s.lower().startswith(old):
            return str(new / s[len(old):])
    return str(path)

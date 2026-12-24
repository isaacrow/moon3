"""Manuscript reader. Every cache and temporary file stays on this drive."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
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

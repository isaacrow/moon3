"""The catalogue as training labels."""
from . import PICS, here
import hashlib
import json
import re
from pathlib import Path

from .text import clean, skeleton

OPEN = re.compile(r"^\s*[\[(]?\s*[اأ]ول[هة][^:]{0,25}:\s*")


def _script(s):
    n, t = "نسخ" in s or "نسح" in s, "نستعليق" in s or "شكست" in s
    if n and t:
        return None                     # mixed hands: no clean label
    return "naskh" if n else "nastaliq" if t else "ruqah" if "رقع" in s else "thuluth" if "ثلث" in s else None


def split_of(call):
    """Stable split by physical volume, so parts of one codex never straddle train and test."""
    vol = re.split(r"[._]", call)[0]
    h = int(hashlib.md5(vol.encode()).hexdigest(), 16) % 100
    return "test" if h < 8 else "val" if h < 14 else "train"


def opening_parts(text):
    """The أوله note, cut where the cataloguer skipped words (...), punctuation dropped."""
    m = OPEN.match(text)
    if not m:
        return []
    parts = re.split(r"\.{2,}|…", text[m.end():])
    parts = [clean(re.sub(r"[^\w\s\u064b-\u0652]", " ", p)) for p in parts]
    return [p for p in parts if len(skeleton(p)) >= 12]


def records():
    with open(PICS / "all_manuscripts.jsonl", encoding="utf-8-sig") as f:
        for row in f:
            r = json.loads(row)
            files = [here(d["path"]) for d in r.get("downloaded_files") or []]
            d = dict(id=r["folder_name"], call=r["call_number"], files=files, title=r["summary"]["title_245"],
                     author=r["summary"]["author_100"], date=r["summary"]["date_264"], opening=[], script=None,
                     lines=None, split=split_of(r["call_number"]))
            for fl in r["fields"]:
                for k, v in fl.get("subfields") or []:
                    if fl["tag"] == "500" and not d["opening"]:
                        d["opening"] = opening_parts(v)
                    elif fl["tag"] == "340" and k == "d":
                        d["script"] = _script(v)
                    elif fl["tag"] == "300" and k == "a" and (m := re.search(r"(\d+)\s*سطر", v)):
                        d["lines"] = int(m[1])
            yield d

"""Adds the vowel marks a manuscript leaves out, so that a voice reads formal Arabic and does not guess.  For the ear only.
Model: CATT, encoder only, by Abjad AI (Apache 2.0), github.com/abjadai/catt. Runs on the processor, beside training."""
import re
import threading

import numpy as np

from . import ROOT

HOME = ROOT / "models/vowels"
AR = "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي"
_LET = dict(zip("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي", "'|>&<}Abptvj" + "Hxd*rzs$SDTZEgfqklmnhwYy"))
_IDS = {c: i + 3 for i, c in enumerate(" $&'*<>ADEHSTYZbdfghjklmnpqrstvwxyz|}")}
IDS = {a: _IDS[b] for a, b in _LET.items()} | {" ": _IDS[" "]}
SH = "\u0651"
TAGS = ["", "", "", "", SH + "\u064f", SH + "\u064c", SH + "\u064e", SH + "\u064b", SH + "\u0650", SH + "\u064d", "\u064b", "\u064d", "\u064c", "\u064e", "\u0650", "\u0652", "\u064f", SH]
SIGN = "\u064b-\u0652\u0670"
_lock, _net = threading.Lock(), []


def ready():
    return (HOME / "encoder.onnx").exists()


def _run(ids):
    with _lock:
        if not _net:
            import onnxruntime as ort
            o = ort.SessionOptions()
            o.intra_op_num_threads = 4
            _net.extend(ort.InferenceSession(str(HOME / f), o, providers=["CPUExecutionProvider"]) for f in ("encoder.onnx", "decoder.onnx"))
    x = np.array([ids], np.int64)
    n = len(ids)
    return _net[1].run(None, dict(enc_src=_net[0].run(None, dict(src=x, src_mask=np.ones((1, 1, n, n), bool)))[0]))[0][0].argmax(-1)


def add(t, stop=True):
    """-> the same text with marks. Marks that were there stay. stop: at a pause the last short vowel is silent, as a reader does"""
    out = []
    for part in re.findall(r"[^.!?؟:\n]{1,500}(?:[.!?؟:\n]+|(?=\s)|$)|.", t.replace("\u0640", ""), flags=re.S):
        got = [(m[1], m[2]) for m in re.finditer(rf"(.)([{SIGN}]*)", part, flags=re.S)]
        ids, at = [], []
        for i, (c, _) in enumerate(got):
            c = "ا" if c == "ٱ" else c
            if c in AR:
                ids.append(IDS[c]); at.append(i)
            elif ids and ids[-1] != IDS[" "]:
                ids.append(IDS[" "]); at.append(-1)
        if not any(i >= 0 for i in at):
            out.append(part)
            continue
        new = [m for _, m in got]
        for i, k in zip(at, _run(ids)):
            if i >= 0 and not new[i]:
                new[i] = TAGS[k] if k < len(TAGS) else ""
        out.append("".join(c + m for (c, _), m in zip(got, new)))
    t = "".join(out)
    if stop:
        t = re.sub(r"(?<=[ء-ي])(\u0651?)[\u064c-\u0650](?=\s*(?:[.!?؟:،,\n«»\")]|$))", r"\1", t)
    return t

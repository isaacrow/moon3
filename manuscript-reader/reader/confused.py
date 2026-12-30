"""Which letters does the large reader take for others?   python -m reader.confused   -> data/confused.json

Measured on the pages kept aside for choices, never on the held-back manuscripts. Training gives lines with these letters more turns.
"""
import json
from collections import Counter
from difflib import SequenceMatcher

from . import ROOT

FILE = ROOT / "data/confused.json"


def count(pairs):
    """[(truth, reading)] in bare letters -> (how often each letter stands there, how often it was wrong, {(letter, taken for)})"""
    n, bad, mix = Counter(), Counter(), Counter()
    for x, y in pairs:
        n.update(x)
        for op, i, j, k, l in SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
            if op != "equal":
                bad.update(x[i:j])
                if j - i == l - k:
                    mix.update(zip(x[i:j], y[k:l]))
    return n, bad, mix


def rates():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))["wrong"]
    except (OSError, ValueError, KeyError):
        return {}


def weight(text, r):
    """How many turns a line gets: 1 for an ordinary one, up to 3 where the hard letters are thick"""
    from .text import skeleton
    s = skeleton(text)
    if not r or not s:
        return 1.
    mean = sum(r.values()) / len(r)
    return min(3., max(.5, (sum(r.get(c, mean) for c in s) / len(s) / (.8 * mean)) ** 2))


def main():
    from .careful import lines
    from .text import skeleton
    from .two import reader
    rows, ims = lines(0, 1100)
    rec, P = reader("large"), []
    rec.room = 6000
    for a in range(0, len(ims), 50):
        P += [(skeleton(r["t"]), skeleton(t)) for r, (t, _, _) in zip(rows[a:a + 50], rec.read(ims[a:a + 50], 16))]
    n, bad, mix = count(P)
    out = dict(wrong={c: round(bad[c] / n[c], 4) for c in n if n[c] > 60}, mixed=[[a, b, k] for (a, b), k in mix.most_common(40)])
    FILE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print("hardest letters", " ".join(f"{c} {100 * v:.0f}%" for c, v in sorted(out["wrong"].items(), key=lambda x: -x[1])[:12]))


if __name__ == "__main__":
    main()

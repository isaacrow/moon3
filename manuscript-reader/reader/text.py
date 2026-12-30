"""Arabic/Persian text helpers: normalisation, visual order, edit distance."""
import re
import unicodedata

MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ئ": "ي", "ؤ": "و",
                      "ة": "ه", "ۀ": "ه", "ک": "ك", "گ": "ك", "ھ": "ه", "ہ": "ه", "پ": "ب", "چ": "ج", "ژ": "ز",
                      "ء": ""})


ONLY_ARABIC = re.compile(r"[\u0621-\u063a\u0641-\u064a\u066e-\u06d3 ]*")


def clean(s):
    """Conservative clean-up that keeps the letters as written."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip()


def skeleton(s):
    """Letters and digits only, spelling variants folded. For matching and fair scoring."""
    s = MARKS.sub("", unicodedata.normalize("NFKC", s or "")).translate(FOLD)
    return re.sub(r"[^\w]|_", "", s)


def visual(s):
    """Logical text -> left-to-right order as it lies on the page (what the CTC network emits)."""
    if ONLY_ARABIC.fullmatch(s):                                    # no digits, brackets or Latin: simply the other way round
        return s[::-1]
    from kraken.lib.functional_im_transforms import text_reorder
    return text_reorder(s, base_dir="R")


def distance(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def cer(pred, ref):
    return distance(pred, ref) / max(1, len(ref))

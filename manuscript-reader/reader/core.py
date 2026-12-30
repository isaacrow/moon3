"""Find lines on a page and read them."""
from . import ROOT, here  # noqa: F401  (sets cache folders first)
import json
import warnings
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps

from . import quiet
from .text import visual

warnings.filterwarnings("ignore")
Image.MAX_IMAGE_PIXELS = 300_000_000
SEG_MODEL = ROOT / "models/athar-seg/model.mlmodel"
BASE_MODEL = ROOT / "models/phoenix/model.mlmodel"
BEST_MODEL = ROOT / "models/mine/best.pt"
MAX_SIDE = 3600


if torch.cuda.is_available():
    torch.cuda.set_per_process_memory_fraction(.85)         # an honest error beats silently spilling into slow memory
    torch.backends.cudnn.benchmark = False


def device():
    return "cuda" if torch.cuda.is_available() else "cpu"


def open_page(path):
    im = ImageOps.exif_transpose(Image.open(here(path))).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return im


class LineFinder:
    def __init__(self, model=SEG_MODEL):
        from kraken.configs import SegmentationInferenceConfig
        from kraken.tasks import SegmentationTaskModel
        self.m = SegmentationTaskModel.load_model(model)
        self.cfg = SegmentationInferenceConfig(accelerator="cuda" if device() == "cuda" else "cpu",
                                               device=[0] if device() == "cuda" else "auto",
                                               text_direction="horizontal-rl")

    def __call__(self, im):
        if im.width > 1.8 * im.height:                               # a strip or a single line: lay it on an empty page, or it is blown up to a giant
            px = np.asarray(im.convert("RGB").resize((64, 64)))
            page = Image.new("RGB", (im.width, round(im.width / 1.5)), tuple(int(v) for v in np.percentile(px.reshape(-1, 3), 75, axis=0)))
            page.paste(im.convert("RGB"), (0, 0))
            im = page
        return self.m.predict(im, self.cfg)


def crop_lines(im, seg):
    """[(crop, line)] with curved lines straightened, in reading order."""
    from kraken.lib.segmentation import extract_polygons
    from dataclasses import replace
    out = []
    for ln in seg.lines:
        try:
            c, _ = next(extract_polygons(im, replace(seg, lines=[ln], regions={}, line_orders=[])))
            if c.width >= 24 and c.height >= 8:
                out.append((c, ln))
        except (ValueError, StopIteration):
            continue
    return out


class Recognizer:
    """Phoenix, or your own fine-tuned copy of it."""
    room = 20000                                                     # widths of the lines read at once, added up; less where the card is shared

    def __init__(self, weights=None, dev=None):
        from kraken.models.loaders import load_models
        self.net = load_models(BASE_MODEL)[0]
        self.dev = dev or device()
        weights = Path(weights) if weights else None                # None or False: plain Phoenix
        self.name = "phoenix"
        if weights:
            ck = torch.load(weights, map_location="cpu", weights_only=True)
            if ck.get("codec"):
                self._resize(ck["codec"])
            self.net.nn.load_state_dict(ck["state"])
            self.name = str(weights)
        self.net.nn.to(self.dev).eval()
        self.height = self.net.input[2] if self.net.input[2] > 1 else self.net.input[1]

    @property
    def codec(self):
        return self.net.codec

    def _resize(self, c2l):
        """Swap in a larger alphabet, keeping what the output layer already knows."""
        from kraken.lib.codec import PytorchCodec
        out = self.net.nn[-1].lin
        n = max(max(v) for v in c2l.values()) + 1
        if n != out.out_features:
            new = torch.nn.Linear(out.in_features, n)
            with torch.no_grad():
                k = min(n, out.out_features)
                new.weight[:k] = out.weight[:k]
                new.bias[:k] = out.bias[:k]
                if n > k:
                    new.bias[k:] = out.bias[1:k].min()
            self.net.nn[-1].lin = new
        self.net.codec = PytorchCodec(c2l)

    def extend_alphabet(self, chars):
        c2l = dict(self.codec.c2l)
        top = max(max(v) for v in c2l.values())
        for c in sorted(set(chars) - set(c2l)):
            top += 1
            c2l[c] = [top]
        self._resize(c2l)
        self.net.nn.to(self.dev)

    def tensor(self, crop, pad=16):
        g = crop.convert("L")
        w = max(8, round(g.width * self.height / g.height))
        a = np.asarray(g.resize((min(w, 4000), self.height), Image.LANCZOS), np.float32) / 255
        return torch.from_numpy(np.pad(1 - a, ((0, 0), (pad, pad))))

    def steps(self, crop):
        """How many time steps the network emits for this crop."""
        w = round(crop.width * self.height / crop.height) + 32
        if not hasattr(self, "_stride"):
            with torch.inference_mode():
                self._stride = 1600 / self.logits(torch.zeros(1, 1, self.height, 1600), torch.tensor([1600]))[0].shape[-1]
        return w / self._stride

    def batch(self, tensors):
        ws = torch.tensor([t.shape[1] for t in tensors])
        x = torch.zeros(len(tensors), 1, self.height, int(ws.max()))
        for i, t in enumerate(tensors):
            x[i, 0, :, :t.shape[1]] = t
        return x, ws

    def hidden(self, x, ws):
        """(N, F, T) what the last layer before the letters sees."""
        got = []
        h = self.net.nn[-1].register_forward_pre_hook(lambda m, a: got.append(a[0]))
        try:
            _, lens = self.logits(x, ws)
        finally:
            h.remove()
        return got[0].squeeze(2), lens

    def logits(self, x, ws):
        """(N, C, T) raw scores and the valid length of each line."""
        y, lens = self.net.nn(x.to(self.dev), ws)
        return y.squeeze(2), lens

    @torch.inference_mode()
    def log_probs(self, crops, bs=16):
        """One (T, C) log-probability matrix per crop."""
        ts = [self.tensor(c) for c in crops]
        res = [None] * len(ts)
        order = sorted(range(len(ts)), key=lambda i: ts[i].shape[1])
        groups, cur = [], []
        for i in order:                                     # narrow first; stay well inside the card's memory
            if cur and (len(cur) >= bs or ts[i].shape[1] * (len(cur) + 1) > self.room):
                groups.append(cur)
                cur = []
            cur.append(i)
        for idx in groups + [cur] * bool(cur):
            y, lens = self.logits(*self.batch([ts[i] for i in idx]))
            y = y.log_softmax(1)
            for j, i in enumerate(idx):
                res[i] = y[j, :, :int(lens[j])].T.float().cpu()
        return res

    def decode(self, lp):
        """Greedy reading -> (text, confidence, [(char, start, end, conf)]) in logical order."""
        conf, lab = lp.exp().max(1)
        chars, prev = [], 0
        for t, (l, c) in enumerate(zip(lab.tolist(), conf.tolist())):
            if l and l != prev:
                chars.append([self.codec.l2c_single.get(l, ""), t, t, c])
            elif l:
                chars[-1][2] = t
                chars[-1][3] = max(chars[-1][3], c)
            prev = l
        text = visual("".join(c[0] for c in chars)).strip()
        return text, (float(np.mean([c[3] for c in chars])) if chars else 0.0), chars

    def read(self, crops, bs=16):
        quiet.hold()
        return [self.decode(lp) for lp in self.log_probs(crops, bs)] if crops else []


def read_page(path, finder, rec):
    im = open_page(path)
    seg = finder(im)
    cl = crop_lines(im, seg)
    return im, cl, rec.read([c for c, _ in cl])


def dump(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def open_reader(weights=None, dev=None):
    """The best reader available, whichever kind it is."""
    w = Path(weights) if weights else BEST_MODEL
    if w.exists() and torch.load(w, map_location="cpu", weights_only=True).get("arch") == "big":
        from .bignet import BigReader
        return BigReader(w, dev=dev)
    return Recognizer(w if w.exists() else None, dev)

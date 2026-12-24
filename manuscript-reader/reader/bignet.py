"""A larger letter reader: residual CNN -> column pooling -> BiLSTMs -> CTC, with a CTC shortcut
from the CNN while training (Retsinas et al., Best Practices for an HTR System)."""
from . import ROOT
from types import SimpleNamespace

import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence

from .core import Recognizer, device


class Block(nn.Module):
    def __init__(self, a, b, stride=(1, 1)):
        super().__init__()
        self.f = nn.Sequential(nn.Conv2d(a, b, 3, stride, 1, bias=False), nn.GroupNorm(16, b), nn.SiLU(inplace=True),
                               nn.Conv2d(b, b, 3, 1, 1, bias=False), nn.GroupNorm(16, b))
        self.s = nn.Identity() if a == b and stride == (1, 1) else nn.Sequential(nn.Conv2d(a, b, 1, stride, bias=False), nn.GroupNorm(16, b))

    def forward(self, x):
        return F.silu(self.f(x) + self.s(x))


class BigNet(nn.Module):
    """96 pixels high; one time step per 4 pixels (5 pixels of the stored 120-high lines)."""

    def __init__(self, classes, width=(48, 96, 192, 320), hidden=384, layers=3, drop=.3):
        super().__init__()
        a, b, c, d = width
        self.stem = nn.Sequential(nn.Conv2d(1, a, 5, (2, 2), 2, bias=False), nn.GroupNorm(16, a), nn.SiLU(inplace=True))
        self.body = nn.Sequential(Block(a, a), Block(a, b, (2, 2)), Block(b, b), nn.Dropout2d(.05), Block(b, c, (2, 1)), Block(c, c),
                                  Block(c, c), nn.Dropout2d(.1), Block(c, d, (2, 1)), Block(d, d), nn.Dropout2d(.1))
        self.col = nn.Conv1d(d * 3, 512, 1)                     # top / middle / bottom bands keep dots apart from letters
        self.rnn = nn.LSTM(512, hidden, layers, bidirectional=True, batch_first=True, dropout=drop)
        self.drop = nn.Dropout(drop)
        self.lin = nn.Linear(2 * hidden, classes)
        self.short = nn.Conv1d(512, classes, 3, padding=1)

    def forward(self, x, ws, feats=False):
        x = F.interpolate(x, (96, max(8, round(x.shape[3] * .8))), mode="bilinear", antialias=True, align_corners=False)
        lens = ((ws.float() * .8).long() // 4).clamp(min=1)
        with torch.autocast("cuda", torch.bfloat16, enabled=x.is_cuda):      # fast for the CNN; the LSTM stays in full precision
            h = self.body(self.stem(x))
        h = h.float()
        h = F.adaptive_max_pool2d(h, (3, h.shape[3]))
        h = F.silu(self.col(h.flatten(1, 2)))
        lens = lens.clamp(max=h.shape[2])
        p = pack_padded_sequence(self.drop(h.transpose(1, 2)), lens.cpu(), batch_first=True, enforce_sorted=False)
        r, _ = pad_packed_sequence(self.rnn(p)[0], batch_first=True, total_length=h.shape[2])
        self.aux = self.short(h) if self.training else None
        if feats:
            return r.transpose(1, 2), lens
        return self.lin(self.drop(r)).transpose(1, 2), lens


class BigReader(Recognizer):
    height = 120

    def __init__(self, weights=None, codec=None, dev=None):
        from kraken.lib.codec import PytorchCodec
        ck = torch.load(weights, map_location="cpu", weights_only=True) if weights else None
        c2l = ck["codec"] if ck else codec
        self.dev, self.name = dev or device(), str(weights or "big, new")
        nnet = BigNet(max(max(v) for v in c2l.values()) + 1)
        if ck:
            nnet.load_state_dict(ck["state"])
        self.net = SimpleNamespace(nn=nnet.to(self.dev).eval(), codec=PytorchCodec(c2l))

    def _resize(self, c2l):
        from kraken.lib.codec import PytorchCodec
        n, m = max(max(v) for v in c2l.values()) + 1, self.net.nn
        if n != m.lin.out_features:
            old, olds, k = m.lin, m.short, min(n, m.lin.out_features)
            m.lin, m.short = nn.Linear(old.in_features, n), nn.Conv1d(512, n, 3, padding=1)
            with torch.no_grad():
                for new, o in ((m.lin, old), (m.short, olds)):
                    new.weight[:k], new.bias[:k] = o.weight[:k].cpu(), o.bias[:k].cpu()
            m.to(self.dev)
        self.net.codec = PytorchCodec(c2l)

    def logits(self, x, ws):
        return self.net.nn(x.to(self.dev), ws)

    def hidden(self, x, ws):
        return self.net.nn(x.to(self.dev), ws, feats=True)

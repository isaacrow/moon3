"""Do a line's label start and end where the writing does?

A matched label can miss a word at either end, or hold one too many. The words around it are known from the typed book,
so the reader scores every variant against the picture and the likeliest one is kept.
"""
import numpy as np
import torch

from .text import visual

MORE, LESS = 3, 1                                                    # words that may be added or dropped at each end


def variants(before, words, after):
    """[(added at start, added at end, words)]; negative = dropped"""
    out = []
    for i in range(-LESS, min(MORE, len(before)) + 1):
        for j in range(-LESS, min(MORE, len(after)) + 1):
            w = words[max(0, -i):len(words) - max(0, -j)]
            if len(w) >= 2 or (i >= 0 and j >= 0):
                out.append((i, j, (before[len(before) - i:] if i > 0 else []) + w + (after[:j] if j > 0 else [])))
    return out


@torch.inference_mode()
def settle(rec, ims, items, gain=3., budget=16000):
    """items: [(before, words, after)] per picture -> [(words, start change, end change)]"""
    from .train import target
    rec.net.nn.eval()
    c2l = {k: v[0] for k, v in rec.codec.c2l.items() if len(v) == 1}
    enc = lambda w: [c2l[c] for c in visual(target(" ".join(w))) if c in c2l]
    out, order, at = [None] * len(ims), sorted(range(len(ims)), key=lambda i: ims[i].width), 0
    while at < len(order):
        n = at + 1
        while n < len(order) and (ims[order[n]].width + 32) * (n - at + 1) <= budget:
            n += 1
        part, at = order[at:n], n
        ws = torch.tensor([ims[i].width + 32 for i in part])
        x = torch.zeros(len(part), 1, ims[part[0]].height, int(ws.max()))
        for k, i in enumerate(part):
            a = 1 - np.asarray(ims[i].convert("L"), np.float32) / 255
            x[k, 0, :, 16:16 + a.shape[1]] = torch.from_numpy(a)
        y, lens = rec.logits(x, ws)
        lp = y.float().log_softmax(1).permute(2, 0, 1)
        own, V, Y = [], [], []
        for k, i in enumerate(part):
            for v in variants(*items[i]):
                own.append(k), V.append(v), Y.append(enc(v[2]))
        cost = []
        for a in range(0, len(own), 256):                            # many variants of each line at once
            o, z = own[a:a + 256], Y[a:a + 256]
            cost.append(torch.nn.functional.ctc_loss(lp[:, o], torch.tensor([c for s in z for c in s], device=lp.device), lens.cpu().long()[o],
                                                     torch.tensor([len(s) for s in z]), reduction="none").cpu())
        cost = torch.cat(cost).numpy()
        cost[~np.isfinite(cost) | (cost <= 0)] = 1e9
        for k, i in enumerate(part):
            idx = [q for q, o in enumerate(own) if o == k]
            base = next(q for q in idx if V[q][:2] == (0, 0)) if any(V[q][:2] == (0, 0) for q in idx) else idx[0]
            best = min(idx, key=lambda q: cost[q])
            b = best if cost[best] < cost[base] - gain else base
            out[i] = (V[b][2], V[b][0], V[b][1])
    return out


def test(n=240):
    """Spoil labels whose truth is known and see how many come back."""
    import io
    import json
    import random
    from PIL import Image
    from .core import open_reader
    from .pack import PACK
    rng, rec = random.Random(3), open_reader()
    for src in ("amidda", "muharaf"):
        L = [r for r in map(json.loads, open(PACK / f"{src}.jsonl", encoding="utf-8")) if r["split"] != "train" and 6 <= len(r["t"].split()) <= 20 and r["w"] < 1600]
        S, f = rng.sample(L, n), open(PACK / f"{src}.bin", "rb")
        spare = [w for r in rng.sample(L, 80) for w in r["t"].split()]
        some = lambda k: [rng.choice(spare) for _ in range(k)]
        ims, items, truth, was = [], [], [], []
        for r in S:
            f.seek(r["o"])
            ims.append(Image.open(io.BytesIO(f.read(r["s"]))))
            w, i, j = r["t"].split(), rng.choice([-1, 0, 0, 1, 2]), rng.choice([-1, 0, 0, 1, 2])      # i, j > 0: that many words were lost
            keep = w[max(0, i):len(w) - max(0, j)]
            a, b = some(1) if i < 0 else [], some(1) if j < 0 else []
            items.append((some(3) + w[:max(0, i)], a + keep + b, w[len(w) - max(0, j):] + some(3)))
            truth.append(w), was.append(a + keep + b)
        got = settle(rec, ims, items)
        ok = lambda A: sum(a == b for a, b in zip(A, truth)) / n
        good = [i for i in range(n) if was[i] == truth[i]]
        print(src, f"right at first {ok(was):.0%}, after {ok([g[0] for g in got]):.0%}; labels that were right and stayed right {sum(got[i][0] == truth[i] for i in good) / len(good):.0%}")


if __name__ == "__main__":
    test()

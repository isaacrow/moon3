"""Fine-tune the reader.

python -m reader.train --minutes 120 --sources mine muharaf arams openiti
Resumes from the best model so far, so every correction you add makes it smarter.
A new model only replaces the current one if it reads your own validation pages better
and does not forget the public ones.
"""
from . import quiet
from . import ROOT
import argparse
import io
import json
import math
import os
import random
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageFilter
from torch.utils.data import DataLoader, Dataset

from .core import BEST_MODEL, Recognizer, dump, open_reader
from .pack import PACK
from .text import MARKS, clean, distance, skeleton, visual

OWN = ("mine", "matched", "corrections")               # what comes from this collection


def target(text):
    """Bare letters: catalogue labels carry no vowel marks, so the model learns one convention."""
    return clean(MARKS.sub("", text))


def load(source, split):
    rows, f = [], PACK / f"{source}.jsonl"
    if not f.exists():
        return rows
    for l in open(f, encoding="utf-8"):
        r = json.loads(l)
        if r["split"] == split:
            r["src"], r["t"] = source, target(r["t"])
            rows.append(r)
    if source == "corrections":                       # corrected twice: the last word wins; empty means taken back
        rows = [r for r in {(r["page"], r["line"]): r for r in rows}.values() if not r.get("part")]      # nor lines only partly put right
    if source in ("mine", "matched", "pseudo") and (PACK / "corrections.jsonl").exists():
        fixed = {(r["page"], r["line"]) for r in load("corrections", split)}      # a person knows better than a match
        rows = [r for r in rows if (r["page"], r["line"]) not in fixed]
    if split == "train" and source in ("mine", "matched") and (PACK / "checked.json").exists():      # reader.check: 0 is a wrong label, 2 teaches most
        W = json.loads((PACK / "checked.json").read_text()).get(source, {})
        rows = [dict(r, k=W.get(f"{r['page']}/{r['line']}", 1)) for r in rows]
        rows = [r for r in rows if r["k"]]
    return [r for r in rows if r["t"] and r["w"] / 8 > len(r["t"]) and r["w"] <= 3200]


class Lines(Dataset):
    def __init__(self, rows, codec, augment):
        self.rows, self.augment, self.f = rows, augment, {}
        self.c2l = {k: v[0] for k, v in codec.c2l.items() if len(v) == 1}

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        f = self.f.get(r["src"]) or self.f.setdefault(r["src"], open(PACK / f"{r['src']}.bin", "rb"))
        f.seek(r["o"])
        im = Image.open(io.BytesIO(f.read(r["s"]))).convert("L")
        if self.augment:
            im = shake(im)
        a = 1 - np.asarray(im, np.float32) / 255
        if self.augment and random.random() < .3:
            a = np.clip(a + np.random.normal(0, random.uniform(.01, .06), a.shape).astype(np.float32), 0, 1)
        y = [self.c2l[c] for c in visual(r["t"]) if c in self.c2l]
        return torch.from_numpy(np.pad(a, ((0, 0), (16, 16)))), y, i


def shake(im):
    """Vary slant, size, ink and sharpness the way hands and cameras do."""
    w, h = im.size
    bg = int(np.percentile(im, 85))
    if random.random() < .6:
        k, s = random.uniform(-.18, .18), random.uniform(.88, 1.1)
        im = im.transform((w, h), Image.AFFINE, (1, k, -k * h / 2, random.uniform(-.006, .006), 1 / s,
                                                  h / 2 - h / (2 * s) + random.uniform(-5, 5)), Image.BILINEAR, fillcolor=bg)
    if random.random() < .4:
        im = im.resize((max(8, int(w * random.uniform(.88, 1.35))), h), Image.BILINEAR)
    if random.random() < .15:                           # a dry pen: thin strokes and small dots almost gone
        im = Image.blend(im, im.filter(ImageFilter.MaxFilter(3)), random.uniform(.4, 1))
    if random.random() < .15 and w > 60:                # ink that fades along the line
        x0 = random.randint(0, w - 40)
        x1 = min(w, x0 + random.randint(40, 400))
        part = im.crop((x0, 0, x1, h))
        im.paste(Image.blend(part, Image.new("L", part.size, bg), random.uniform(.2, .55)), (x0, 0))
    if random.random() < .25:
        im = im.filter(ImageFilter.GaussianBlur(random.uniform(.4, 1.4)))
    if random.random() < .5:
        g = random.uniform(.7, 1.4)
        im = im.point([int(255 * (v / 255) ** g) for v in range(256)])
    return im


def collate(batch):
    ws = torch.tensor([b[0].shape[1] for b in batch])
    x = torch.zeros(len(batch), 1, batch[0][0].shape[0], int(ws.max()))
    for i, (a, _, _) in enumerate(batch):
        x[i, 0, :, :a.shape[1]] = a
    return x, ws, torch.tensor([v for b in batch for v in b[1]]), torch.tensor([len(b[1]) for b in batch]), [b[2] for b in batch]


def batches(rows, budget, epoch_rows=None):
    """Similar widths together, sized to fit the graphics memory."""
    idx = epoch_rows if epoch_rows is not None else range(len(rows))
    idx = sorted(idx, key=lambda i: rows[i]["w"] + random.random() * 80)
    out, cur, wide = [], [], 0
    for i in idx:
        wide = max(wide, rows[i]["w"])
        if cur and wide * (len(cur) + 1) > budget:
            out.append(cur)
            cur, wide = [], rows[i]["w"]
        cur.append(i)
    if cur:
        out.append(cur)
    random.shuffle(out)
    return out


@torch.inference_mode()
def evaluate(rec, rows, budget=20000):
    """Corpus error rate per source, on folded letters without spaces."""
    rec.net.nn.eval()
    ds, tot = Lines(rows, rec.codec, False), {}
    for b in batches(rows, budget):
        x, ws, _, _, ids = collate([ds[i] for i in b])
        y, lens = rec.logits(x, ws)
        y = y.float().log_softmax(1)
        for j, i in enumerate(ids):
            p, r = skeleton(rec.decode(y[j, :, :int(lens[j])].T.cpu())[0]), skeleton(rows[i]["t"])
            t = tot.setdefault(rows[i]["src"], [0, 0])
            t[0] += distance(p, r)
            t[1] += len(r)
    return {k: v[0] / max(1, v[1]) for k, v in tot.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=120)
    ap.add_argument("--sources", nargs="+", default=["mine", "matched", "corrections", "muharaf", "arams", "openiti", "amidda", "agapet", "hpmd", "lessons"])
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--budget", type=int, default=24000, help="total pixels of width per batch")
    ap.add_argument("--eval-every", type=float, default=12, help="minutes")
    ap.add_argument("--mine-share", type=float, default=.45)
    ap.add_argument("--from-scratch", action="store_true", help="start from Phoenix, not your best model")
    ap.add_argument("--big", action="store_true", help="train the larger network (models/mine/big.pt)")
    ap.add_argument("--keep-every", type=float, default=3, help="minutes between saves that a cut-off run goes on from")
    ap.add_argument("--out", default=None, help="where to keep the best model of this run")
    ap.add_argument("--pseudo-share", type=float, default=.3, help="share of machine-read lines, when there are any")
    ap.add_argument("--letters", action="store_true", help="lines with the letters it mixes up get more turns (data/confused.json)")
    ap.add_argument("--rest", type=float, default=0, help="rest after every step, as a share of the time it took: keeps the computer cool")
    a = ap.parse_args()
    out = Path(a.out) if a.out else BEST_MODEL.with_name("big.pt") if a.big else BEST_MODEL
    random.seed(0), torch.manual_seed(0)
    if a.from_scratch and out.exists():
        out.replace(out.with_name(time.strftime(f"{out.stem}-%Y%m%d-%H%M%S.pt")))
    if a.big:
        from .bignet import BigReader
        rec = BigReader(out) if out.exists() else BigReader(codec=Recognizer().codec.c2l)
    elif out.exists():
        rec = open_reader(out)
    elif a.from_scratch:
        rec = Recognizer(weights=False)
    else:
        rec = open_reader()
    rows = {s: load(s, "train") for s in a.sources}
    rows = {s: r for s, r in rows.items() if r}
    val = []
    for s in a.sources:
        if s in ("corrections", "pseudo"):
            continue
        v = load(s, "val")
        random.Random(0).shuffle(v)
        val += v[:600]
    count = {}
    for r in sum(rows.values(), []):
        for c in r["t"]:
            count[c] = count.get(c, 0) + 1
    rec.extend_alphabet([c for c, n in count.items() if n >= 40])
    flat = sum(rows.values(), [])
    pools, k = {}, 0
    for s, r in rows.items():
        pools[s] = list(range(k, k + len(r)))
        k += len(r)
    own = [s for s in rows if s in OWN]
    pub = [s for s in rows if s not in own + ["pseudo"]]
    print("train lines", {s: len(r) for s, r in rows.items()}, "val", len(val), "alphabet", len(rec.codec.c2l), flush=True)

    half = out.with_suffix(".resume")                   # where a run that was cut off goes on
    same = {k: str(v) for k, v in vars(a).items()}
    old = None
    for f in (half, half.with_suffix(".resume2")):
        if f.exists():
            try:
                old = torch.load(f, map_location="cpu", weights_only=False)
                break
            except Exception as e:                       # the power went while it was being written
                print("unreadable", f.name, type(e).__name__, flush=True)
    if old and (old["args"] != same or old["codec"] != rec.codec.c2l):
        old = None
    if old:
        base, best, bestscore = {}, old["best"], old["bestscore"]
        rec.net.nn.load_state_dict(old["live"])
        print(f"going on from minute {old['spent'] / 60:.1f}, step {old['step']}", flush=True)
    else:
        base = evaluate(rec, val)
        best, bestscore = base, score(base)
        print("start", fmt(base), flush=True)
    ds = Lines(flat, rec.codec, True)
    opt = torch.optim.AdamW(rec.net.nn.parameters(), lr=a.lr, weight_decay=1e-2, betas=(.9, .98))
    ctc = torch.nn.CTCLoss(zero_infinity=True)
    ema = {k: v.detach().clone() for k, v in rec.net.nn.state_dict().items()}
    t0, last, step, hist, losses = time.time(), time.time(), 0, [dict(minute=0, **base)], []
    end = a.minutes * 60
    run = ROOT / "runs" / time.strftime("%Y%m%d-%H%M%S")
    spent, kept = 0, time.time()
    if old:
        opt.load_state_dict(old["opt"])
        ema = {k: v.to(ema[k].device) for k, v in old["ema"].items()}
        step, hist, spent, run = old["step"], old["hist"], old["spent"], Path(old["run"])
        random.seed(step)
        del old

    def keep():
        t = half.with_suffix(".tmp2")
        with open(t, "wb") as f:
            torch.save(dict(args=same, codec=rec.codec.c2l, live=rec.net.nn.state_dict(), ema=ema, opt=opt.state_dict(), step=step, hist=hist,
                            best=best, bestscore=bestscore, spent=time.time() - t0, run=str(run)), f)
            f.flush()
            os.fsync(f.fileno())
        if half.exists():
            half.replace(half.with_suffix(".resume2"))
        t.replace(half)

    turns = None
    if a.letters:
        from .confused import rates, weight
        r_ = rates()
        turns = [weight(r["t"], r_) for r in flat]
        print("extra turns for hard letters:", len(r_), "letters known", flush=True)
    some = lambda pool, k: random.choices(pool, weights=[turns[i] for i in pool] if turns else None, k=k)

    def endless():
        """Rounds of 6,000 lines, a fixed share of them yours."""
        while True:
            n, pick = 6000, []
            if own:
                pool = [i for s in own for i in pools[s] for _ in range(4 if s == "corrections" else flat[i].get("k", 1) + (flat[i].get("script") in ("nastaliq", "ruqah", "thuluth")))]
                pick += some(pool, int(n * (a.mine_share if pub else 1)))
            left = n - len(pick)
            if "pseudo" in pools:
                pick += random.choices(pools["pseudo"], k=int(n * a.pseudo_share))
                left -= int(n * a.pseudo_share)
            size = {s: len(pools[s]) ** .5 for s in pub}
            for s in pub:
                pick += some(pools[s], int(left * size[s] / sum(size.values())))
            yield from batches(flat, a.budget, pick)

    dl = DataLoader(ds, batch_sampler=endless(), collate_fn=collate, num_workers=2, pin_memory=True, prefetch_factor=4)          # five helpers ran Windows out of memory
    for x, ws, y, yl, _ in dl:
        if spent is not None:                           # the clock starts when data flows
            t0, last, kept, spent = time.time() - spent, time.time(), time.time(), None
        away = quiet.aside(rec.net.nn, opt, (ema,)) if step % 4 == 0 else 0
        t0, last, kept = t0 + away, last + away, kept + away
        el, begun = time.time() - t0, time.time()
        if el > end:
            break
        lr = a.lr * min(1, (step + 1) / 300) * (.03 + .97 * .5 * (1 + math.cos(math.pi * min(1, el / end))))
        for g in opt.param_groups:
            g["lr"] = lr
        rec.net.nn.train()
        o, lens = rec.logits(x, ws)                         # half precision makes these LSTMs four times slower
        loss = ctc(o.float().log_softmax(1).permute(2, 0, 1), y, lens.cpu().long(), yl)
        if getattr(rec.net.nn, "aux", None) is not None:
            loss = loss + .1 * ctc(rec.net.nn.aux.float().log_softmax(1).permute(2, 0, 1), y, lens.cpu().long(), yl)
        if not torch.isfinite(loss):
            opt.zero_grad(set_to_none=True)
            continue
        loss.backward()
        torch.nn.utils.clip_grad_norm_(rec.net.nn.parameters(), 1.0)
        opt.step()
        opt.zero_grad(set_to_none=True)
        step += 1
        losses.append(loss.item())
        d = min(.999, (1 + step) / (10 + step))
        with torch.no_grad():
            for k, v in rec.net.nn.state_dict().items():
                if v.is_floating_point():
                    ema[k].lerp_(v, 1 - d)
                else:
                    ema[k].copy_(v)
        if a.rest:
            torch.cuda.synchronize()
            nap = min(2., a.rest * (time.time() - begun))
            time.sleep(nap)
            t0 += nap                                       # resting is not learning time
        if time.time() - last > a.eval_every * 60:
            best, bestscore = check(rec, ema, val, best, bestscore, out, hist, t0, step, losses, run)
            last, losses = time.time(), []
        if time.time() - kept > a.keep_every * 60:
            keep()
            kept = time.time()
    check(rec, ema, val, best, bestscore, out, hist, t0, step, losses, run)
    for f in (half, half.with_suffix(".resume2")):
        f.unlink(missing_ok=True)
    print("training finished", flush=True)
    os._exit(0)                                         # everything is saved; Windows sometimes crashes closing the loader


def score(r):
    """Your manuscripts count for half, public sets for the other half."""
    own = [v for k, v in r.items() if k in OWN]
    pub = [v for k, v in r.items() if k not in OWN]
    if not own or not pub:
        return float(np.mean(own + pub))
    return .5 * float(np.mean(own)) + .5 * float(np.mean(pub))


def fmt(r):
    return " ".join(f"{k} {v:.1%}" for k, v in r.items())


def check(rec, ema, val, best, bestscore, out, hist, t0, step, losses, run):
    live = {k: v.detach().clone() for k, v in rec.net.nn.state_dict().items()}
    rec.net.nn.load_state_dict(ema)
    r = evaluate(rec, val)
    s = score(r)
    hist.append(dict(minute=round((time.time() - t0) / 60, 1), step=step, loss=float(np.mean(losses or [0])), **r))
    print(f"{hist[-1]['minute']:6.1f} min  step {step}  loss {hist[-1]['loss']:.3f}  {fmt(r)}", "  << best" if s < bestscore else "", flush=True)
    if s < bestscore:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        arch = "big" if type(rec).__name__ == "BigReader" else "phoenix"
        with open(tmp, "wb") as f:
            torch.save(dict(state=ema, codec=rec.codec.c2l, val=r, arch=arch), f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(out)
        best, bestscore = r, s
    dump(hist, run / "history.json")
    rec.net.nn.load_state_dict(live)
    return best, bestscore


if __name__ == "__main__":
    main()

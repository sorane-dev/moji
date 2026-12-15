"""Fit and audit a gap predictor on static families disjoint by character."""

from argparse import ArgumentParser
from copy import deepcopy
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from blocks import seed_all, ema_update, save_weights
from cut_design import SETS, family, subset
from gap_model import Opening, objective, restore, offset
from gap_data import VERSION
from print_data import KANA
from sources import ROOT, hash_of, fonts


class Cases:
    def __init__(self, root, split):
        self.all = []
        self.version = {}
        self.count = 0
        self.codes = 0
        files = fonts(root)
        for name in SETS[split]:
            path = root / "gap-data" / (name + ".npz")
            self.version[name] = hash_of(path)
            with np.load(path) as z:
                assert int(z["version"]) == VERSION and str(z["chars"]) == subset(root, name)
                assert list(z["sources"]) == [hash_of(files[k]) for k in family(name)]
                ab = z["rows"]
                kana = np.array([c in KANA for c in str(z["chars"])], int)[ab]
                geo = torch.from_numpy(z["geo"].astype(np.float32))
                view = torch.from_numpy(z["view"])
                goal = torch.from_numpy(z["goal"])
                ref = torch.from_numpy(z["cond"])
                self.count += goal.numel()
                self.codes += len(np.unique(ab))
            ix = torch.from_numpy(kana)
            self.all.append((geo, view, goal, ref, ix))
        print(split, self.count, self.codes, flush=True)

    def sample(self, rng, batch):
        # Balance families. Within a family sample any observed change
        # at each white interval with equal probability.
        j = int(rng.integers(0, len(self.all)))
        z, view, goal, s, ix = self.all[j]
        k = torch.randint(len(z), (batch,))
        styles = torch.randint(goal.size(1), (batch,))
        script = ix[k]
        return (z[k], view[k], s[script, styles], script.float()), goal[k, styles]


@torch.inference_mode()
def trials(model, pack):
    rows = []
    model.eval()
    for z, view, goal, s, ix in pack.all:
        vals = []
        for start in range(0, len(z), 8192):
            p = slice(start, start + 8192)
            for j in range(goal.size(1)):
                args = z[p], view[p], s[ix[p], j], ix[p].float()
                base = offset(args[0], args[2])
                d, logit = model(*args)
                vals.append(torch.stack([goal[p, j], base, d, logit.sigmoid(), ix[p].float()], 1))
        rows.append(torch.cat(vals).numpy())
    return rows


def rank_auc(y, p):
    from scipy.stats import rankdata

    n = int(y.sum())
    m = len(y) - n
    return float((rankdata(p)[y].sum() - 0.5 * n * (n + 1)) / (n * m)) if n * m else None


def summary(vals, full=False):
    y, base, d, prob, kana = vals.T
    hit = y >= 1.0
    mae = np.mean(abs(d - y))
    brier = np.mean((prob - hit) ** 2)
    result = dict(
        n=len(vals),
        mae=float(mae),
        reference=float(np.mean(abs(base - y))),
        open=float(hit.mean()),
        brier=float(brier),
        score=float(mae + 3 * brier),
    )
    if full:
        for name, score, cut in (("rule", base, 1.0), ("learned", prob, 0.5)):
            pred = score >= cut
            result[name] = dict(
                auc=rank_auc(hit, score),
                miss=int((~pred & hit).sum()),
                false_open=int((pred & ~hit).sum()),
                correct=int((pred == hit).sum()),
            )
    return result


def train(a, path):
    tick = monotonic()
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    data = Cases(a.root, "train")
    val = Cases(a.root, "val")
    args = dict(d=a.width, layers=a.layers, blind=a.blind)
    model = Opening(**args)
    ema = deepcopy(model).eval().requires_grad_(False)
    path.mkdir(exist_ok=True, parents=True)
    if (path / "model.safetensors").exists():
        raise FileExistsError("choose another output or use --evaluate")
    config = dict(
        structure=args,
        parameters=sum(x.numel() for x in model.parameters()),
        seed=a.seed,
        steps=a.steps,
        batch=a.batch,
        sources=data.version,
        validation=val.version,
        rows=data.count,
    )
    (path / "config.json").write_text(json.dumps(config, indent=1) + "\n")
    opt = torch.optim.AdamW(model.parameters(), lr=0.001, betas=(0.9, 0.98), weight_decay=0.021)
    best = 1.0e8
    total = 0.0
    for step in range(1, a.steps + 1):
        t, goal = data.sample(rng, a.batch)
        for g in opt.param_groups:
            g["lr"] = (
                0.0009
                * min(1.0, 0.08 + step / 400)
                * (0.12 + 0.88 * math.cos(0.5 * math.pi * step / a.steps) ** 2)
            )
        opt.zero_grad(set_to_none=True)
        loss = objective(model(*t), goal)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.7)
        opt.step()
        ema_update(ema, model, min(0.993, step / (step + 13)))
        total += float(loss.detach())
        if not np.isfinite(total):
            raise FloatingPointError("invalid gap loss")
        if not step % 500 or step == a.steps:
            report = summary(np.concatenate(trials(ema, val)))
            report["step"] = step
            print(step, round(total / 500, 5), round(monotonic() - tick, 2), report, flush=True)
            total = 0.0
            with (path / "progress.jsonl").open("a") as stream:
                stream.write(json.dumps(report) + "\n")
            if report["score"] < best:
                best = report["score"]
                save_weights(ema, path)
                (path / "best.json").write_text(json.dumps(report, indent=1) + "\n")


def evaluate(a, path):
    net = restore(path)
    pack = Cases(a.root, a.evaluate)
    arr = trials(net, pack)
    out = {}
    for name, values in [*zip(SETS[a.evaluate], arr, strict=True), ("all", np.concatenate(arr))]:
        summary_by_group = out[name] = {}
        for key, mask in (
            ("full", np.ones(len(values), bool)),
            ("kana", values[:, 4] > 0),
            ("small", abs(values[:, 1] - 1.0) < 1.5),
        ):
            if mask.any():
                summary_by_group[key] = summary(values[mask], True)
        print(name, summary_by_group["full"], flush=True)
    rec = dict(sources=pack.version, model=hash_of(path / "model.safetensors"), results=out)
    (path / (a.evaluate + ".json")).write_text(json.dumps(rec, allow_nan=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--width", type=int, default=96)
    p.add_argument("--layers", type=int, default=3)
    p.add_argument("--blind", action="store_true")
    p.add_argument("--seed", type=int, default=3579)
    p.add_argument("--steps", type=int, default=14000)
    p.add_argument("--batch", type=int, default=1536)
    p.add_argument("--evaluate", choices=["val", "test"])
    a = p.parse_args()
    output = a.out or a.root / ("gap-blind" if a.blind else "gap-model")
    if a.evaluate:
        evaluate(a, output)
    else:
        train(a, output)

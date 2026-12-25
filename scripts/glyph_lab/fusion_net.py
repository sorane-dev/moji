"""Calibrate virtual small rasters using both subdivisions of a single 512 image.

The calibration samples are MJ glyphs excluded from both the integral learner
and the 512 readout. The same code computes every prediction feature from a
single input. The labels appended at training time never reach the reader.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from cell_net import SEEDS, forecast, load, path_for
from comparison import read
from confidence import IMPORTANCE, evaluate
from confidence_net import Calibrator, loss, measure, predict
from critical import RING, sensitive, windows
from fidelity import Master
from highres import IPAMJ
from large_input import QUERY, SIDE, coarse, exact
from large_input_data import COUNTS
from large_input_net import Reader
from large_input_study import frozen as prior
from metrics import save_json
from phase import record
from prepare import digest, split
from scale_data import teach

FINE = 141724
HEADS = {92561: 1.0, 92581: 6.0}
BLOCK = 32
BAND = 20
TRAIN = slice(COUNTS["cal_train"], 8192)
METHODS = (
    "prior",
    "integral",
    "digital",
    "average",
    "calibrated",
    "guarded",
    "smooth",
    "mixed",
)


def cohort(root, part):
    if part not in ("cal_train", "cal_validation"):
        raise ValueError("unexpected calibration population")
    meta = read(root / f"qa/{part}/manifest.json")
    rows = meta["rows"]
    if part == "cal_train":
        if len(rows) != TRAIN.stop:
            raise ValueError("incomplete calibration rows")
        rows = rows[TRAIN]
    if meta["sources"][str(IPAMJ)] != digest(IPAMJ) or any(
        split(r["radical"]) != part[4:] for r in rows
    ):
        raise ValueError("wrong calibration cohort")
    seen = {r["id"] for r in read(root / "train/manifest.json")["rows"]}
    seen.update(
        r["id"]
        for r in read(root / "qa/cal_train/manifest.json")["rows"][: TRAIN.start]
    )
    if seen.intersection(r["id"] for r in rows):
        raise ValueError("duplicate training identity")
    return Master(IPAMJ, rows)


def config(root, s):
    return {
        "prior": prior(root),
        "fine": digest(path_for(root, s, FINE, SIDE)),
        "coarse": [digest(path_for(root, s, k)) for k in SEEDS] if s < 256 else [],
        "block": BLOCK,
        "band": BAND,
        "train": [TRAIN.start, TRAIN.stop],
        "size": s,
        "train_ids": digest(root / "train/manifest.json"),
    }


def path(root, s, k):
    return root / f"fusion/{s}/head-{k}.npz"


def assemble(prior_logit, gray, area, high, low, idx):
    if not (
        area.shape == gray.shape == prior_logit.shape
        and high.shape == low.shape == (3, *area.shape)
    ):
        raise ValueError("misaligned measurements")
    a = prior_logit[idx]
    u = high[(slice(None), *idx)].T
    v = low[(slice(None), *idx)].T
    b = u[:, 1:].mean(1).clip(-15, 15)
    c = v[:, 1:].mean(1).clip(-15, 15)
    mid = 0.4 * a + 0.45 * b + 0.15 * c
    ring = windows(area, idx)
    x = np.column_stack(
        [
            a,
            b,
            c,
            u,
            v,
            u - v,
            b - a,
            c - a,
            gray[idx].astype(np.float32) - 127.5,
            area[idx] - 127.5,
            high[0][idx] - area[idx] + 127.5,
            ring - 127.5,
            windows(high[0], idx) - ring + 127.5,
            windows(prior_logit, idx),
        ]
    )
    residual = area[idx] - 4 * np.rint(area[idx] / 4)
    meta = np.column_stack(
        [
            sensitive(ring),
            (ring[:, RING] < 128).all(1),
            np.abs(residual),
            np.exp(-30 * np.abs(residual)),
        ]
    )
    return np.column_stack(
        [mid, a, b, c, np.arcsinh(x), np.tanh(0.55 * x), meta]
    ).astype(np.float32)


class Monitor:
    def __init__(self, root, s, prior_net=None):
        if s not in QUERY:
            raise ValueError("unknown target size")
        self.prior = Reader(root) if prior_net is None else prior_net
        self.fine = load(root, s, FINE, SIDE)
        self.coarse = [load(root, s, k) for k in SEEDS] if s < 256 else []
        self.s = s

    def features(self, raw):
        s = self.s
        if raw.shape[1:] != (SIDE, SIDE) or raw.dtype != np.uint8:
            raise ValueError("expected 512px observations")
        a, gray = self.prior.outputs(raw, s)
        area = exact(raw, s)
        idx = np.nonzero(np.abs(area - 127.5) <= BAND)
        b = forecast([self.fine], raw, s)
        small = coarse(raw)
        if self.coarse:
            c = forecast(self.coarse, small, s)
        else:
            # 256px is an exact 2x2 reduction; retain this as a distinct cue.
            mu = small.astype(np.float32) - 127.5
            c = np.stack([mu, mu / 2.5, mu / 2.5])
        features = assemble(a, gray, area, b, c, idx)
        return a, gray, idx, features


def samples(source, monitor):
    s = monitor.s
    y = source.images(s)
    raw = teach(source, SIDE)
    output = []
    logits = []
    indices = [[], [], []]
    for k in range(0, len(raw), BLOCK):
        sl = slice(k, k + BLOCK)
        a, _, idx, x = monitor.features(raw[sl])
        label = windows(y[sl], idx)
        isolated = (label[:, 4] >= 128) & (label[:, RING] < 128).all(1)
        output.append(np.column_stack([x, isolated, label[:, 4], sensitive(label)]))
        logits.append(a)
        for dest, v in zip(indices, (idx[0] + k, *idx[1:]), strict=True):
            dest.append(v)
    return (
        torch.from_numpy(np.concatenate(output)),
        y,
        np.concatenate(logits),
        tuple(map(np.concatenate, indices)),
    )


def train_one(root, s, seed, data, val, epochs, start):
    target = path(root, s, seed)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    columns = data.shape[1] - 3
    sample = torch.cat([data[:, :columns], data[:, -2:]], 1)
    sample[:, -1] += (HEADS[seed] - 1) * data[:, -3]
    torch.manual_seed(seed + s)
    net = Calibrator(columns)
    opt = torch.optim.AdamW(net.parameters(), lr=0.002)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00008)
    history = []
    best = np.inf
    for epoch in range(epochs):
        net.train()
        for ids in torch.randperm(len(sample)).split(1536):
            score = loss(net, sample[ids])
            opt.zero_grad(set_to_none=True)
            score.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        sched.step()
        quality = measure(
            predict(net.eval(), val[:, :columns]),
            val[:, -2].numpy(),
            val[:, -1].numpy() > 0,
        )
        quality.update(epoch=epoch + 1, seconds=round(monotonic() - start, 2))
        history.append(quality)
        if quality["score"] < best:
            best = quality["score"]
            chosen = epoch + 1
            record(target, net)
        if epoch % 6 == 0:
            print(
                s,
                seed,
                epoch + 1,
                round(best, 5),
                quality["critical_errors"],
                quality["seconds"],
                flush=True,
            )
    save_json(
        target.with_suffix(".json"),
        {
            "source": config(root, s),
            "model": digest(target),
            "head": seed,
            "columns": columns,
            "history": history,
            "chosen": chosen,
            "count": len(data),
            "boost": HEADS[seed],
        },
    )


def load_head(root, s, k):
    filename = path(root, s, k)
    meta = read(filename.with_suffix(".json"))
    if (
        meta["source"] != config(root, s)
        or meta["model"] != digest(filename)
        or meta["head"] != k
        or meta["boost"] != HEADS[k]
    ):
        raise ValueError("wrong fusion head")
    net = Calibrator(meta["columns"])
    with np.load(filename, allow_pickle=False) as archive:
        net.load_state_dict({n: torch.from_numpy(v) for n, v in archive.items()})
    return net.eval()


def predictions(heads, features):
    a, b, c = features.numpy()[:, 1:4].T
    u, v = [predict(net, features).mean(1) for net in heads]
    return {
        "prior": a,
        "integral": b,
        "digital": c,
        "average": features.numpy()[:, 0],
        "calibrated": u,
        "guarded": v,
        "smooth": 0.4 * a + 0.3 * (u + v),
        "mixed": 0.25 * (a + b + u + v),
    }


def choose(root, s, cal):
    tensor, y, base, idx = cal
    heads = [load_head(root, s, k) for k in HEADS]
    votes = predictions(heads, tensor[:, :-3])
    if not np.array_equal(votes["prior"], base[idx]):
        raise ValueError("baseline changed")
    summary = {}
    for key in METHODS:
        level = base.copy()
        level[idx] = votes[key]
        errors = evaluate(level, y)
        changed, lost = map(int, errors.sum(0))
        z = votes[key]
        ce = np.logaddexp(0, np.where(y[idx] >= 128, -z, z))
        grade = (
            changed
            + IMPORTANCE * lost
            + 0.04 * float(ce[tensor[:, -1].numpy() > 0].sum())
            + 0.004 * float(ce.sum())
        )
        summary[key] = {
            "score": grade,
            "changed": changed,
            "lost": lost,
            "loss": float(ce.mean()),
        }
    winner = min(summary, key=lambda k: summary[k]["score"])
    plan = {
        "size": s,
        "source": config(root, s),
        "heads": [digest(path(root, s, k)) for k in HEADS],
        "validation": summary,
        "winner": winner,
    }
    save_json(root / f"fusion/{s}/selection.json", plan)
    print(
        s,
        winner,
        [(k, x["changed"], x["lost"]) for k, x in summary.items()],
        flush=True,
    )


def train(root, s, epochs):
    start = monotonic()
    monitor = Monitor(root, s)
    validation = samples(cohort(root, "cal_validation"), monitor)
    print(
        s, "validation", len(validation[0]), round(monotonic() - start, 1), flush=True
    )
    data = samples(cohort(root, "cal_train"), monitor)[0]
    print(
        s,
        "training",
        len(data),
        int(data[:, -3].sum()),
        round(monotonic() - start, 1),
        flush=True,
    )
    for seed in HEADS:
        train_one(root, s, seed, data, validation[0], epochs, start)
    choose(root, s, validation)


def read_plan(root, s):
    plan = read(root / f"fusion/{s}/selection.json")
    if (
        plan["source"] != config(root, s)
        or plan["heads"] != [digest(path(root, s, k)) for k in HEADS]
        or plan["size"] != s
        or plan["winner"] != min(METHODS, key=lambda k: plan["validation"][k]["score"])
    ):
        raise ValueError("changed calibration")
    return plan


class Fusion:
    def __init__(self, root):
        common = Reader(root)
        self.monitors = {s: Monitor(root, s, common) for s in QUERY}
        self.modes = {s: read_plan(root, s)["winner"] for s in QUERY}
        self.models = {s: [load_head(root, s, k) for k in HEADS] for s in QUERY}

    def planes(self, raw, s):
        sensor = self.monitors[s]
        head = self.models[s]
        method = self.modes[s]
        for j in range(0, len(raw), BLOCK):
            a, gray, idx, x = sensor.features(raw[j : j + BLOCK])
            values = predictions(head, torch.from_numpy(x))
            a[idx] = values[method]
            spread = np.zeros_like(a)
            spread[idx] = np.stack(
                [values[m] for m in ("prior", "integral", "calibrated", "guarded")]
            ).std(0)
            yield a, gray, spread

    def outputs(self, raw, s):
        odds, gray, _ = map(np.concatenate, zip(*self.planes(raw, s), strict=True))
        return odds, gray


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("size", choices=QUERY, type=int)
    ap.add_argument("--epochs", type=int, default=20)
    a = ap.parse_args()
    torch.set_num_threads(1)
    train(a.root, a.size, a.epochs)

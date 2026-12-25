"""Fuse the local coverage integral with existing image-only measurements.

A pointwise readout uses a separate block of MJ training characters. The
previous confidence networks are examined only after training. Neither
the register of submitted glyphs nor a target tile is an inference input.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive import BUDGETS, ranking
from cell_net import SEEDS, forecast, path_for
from cell_net import load as integral
from comparison import read
from confidence import IMPORTANCE, POLICIES, evaluate, matrix, policies
from confidence import frozen as previous
from confidence_net import (
    BATCH,
    POINTS,
    Calibrator,
    loss,
    measure,
    patches,
    predict,
    read_samples,
)
from confidence_net import SEEDS as OLD
from confidence_net import load as baseline
from critical import RING, sensitive, windows
from grid_sensors import Grid
from metrics import save_json
from phase import record
from prepare import digest
from qa_data import candidates, load
from scale_data import reduce_area
from voting import LEVELS

READOUTS = {174941: 1.0, 174983: 7.0}
METHODS = ("prior", "integral", "fusion", "guarded", "consensus", "balanced")
COHORTS = ("cal_validation", "cal_train")


def inputs(root, s):
    return {
        "prior": digest(root / "confidence/selection.json"),
        "size": s,
        "seeds": list(SEEDS),
        "integral": [digest(path_for(root, s, k)) for k in SEEDS],
        "training": digest(root / "confidence/cal_train.json"),
        "validation": digest(root / "confidence/cal_validation.json"),
    }


def observations(nets, raw, idx, s):
    return np.concatenate(
        [forecast([net], raw, s)[(slice(None), *idx)].T for net in nets], 1
    )


def assemble(x, z):
    if x.ndim != 2 or z.shape != (len(x), len(SEEDS) * 3):
        raise ValueError("wrong number of site measurements")
    votes = z.reshape(len(x), len(SEEDS), 3)
    logit = votes[:, :, 1:].mean((1, 2)).clip(-15, 15)
    raw = x[:, 0]
    mid = (logit + raw) * 0.5
    more = np.column_stack(
        [z, z[:, 1] - raw, z[:, 4] - raw, logit - raw, votes[:, :, 0].mean(1)]
    )
    return np.column_stack([mid, x, np.arcsinh(more), np.tanh(more * 0.5)]).astype(
        np.float32
    )


def examples(root, s, part, nets):
    """Read the earlier observation cache, checking all labels and their order."""
    archive = read_samples(root, part).numpy()
    rows, teacher, _ = load(root, part)
    n = POINTS if part == "cal_train" else len(rows)
    raw = teacher.images(256)[:n]
    answer = teacher.images(s)[:n]
    batches = []
    offset = 0
    for i in range(0, n, BATCH):
        sl = slice(i, i + BATCH)
        for side in LEVELS:
            area = reduce_area(raw[sl], side)
            idx = np.nonzero(np.abs(area - 127.5) <= 20)
            stop = offset + len(idx[0])
            if side == s:
                data = archive[offset:stop]
                truth = answer[sl]
                a = windows(truth, idx)
                if not (
                    np.array_equal(data[:, -2], truth[idx])
                    and np.array_equal(data[:, -1], sensitive(a))
                ):
                    raise ValueError("site order or reference changed")
                isolated = (a[:, 4] >= 128) & (a[:, RING] < 128).all(1)
                z = observations(nets, raw[sl], idx, s)
                x = assemble(data[:, :-2], z)
                batches.append(np.column_stack([x, isolated, data[:, -2:]]))
            offset = stop
    if offset != len(archive):
        raise ValueError("inconsistent sampling policy")
    return torch.from_numpy(np.concatenate(batches))


def readout_path(root, s, k):
    return root / f"cells/{s}/readout-{k}.npz"


def train(root, s, epochs):
    start = monotonic()
    signature = inputs(root, s)
    nets = [integral(root, s, k) for k in SEEDS]
    val, data = (examples(root, s, part, nets) for part in COHORTS)
    cols = data.shape[1] - 3
    print(
        s,
        "sites",
        len(data),
        len(val),
        "isolated",
        int(data[:, -3].sum()),
        round(monotonic() - start, 1),
        flush=True,
    )
    y, w = val[:, -2].numpy(), val[:, -1].numpy() > 0
    for seed, boost in READOUTS.items():
        path = readout_path(root, s, seed)
        if path.exists():
            raise FileExistsError(path)
        torch.manual_seed(seed)
        net = Calibrator(cols)
        opt = torch.optim.AdamW(net.parameters(), lr=0.0022)
        schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
            opt, epochs, eta_min=0.00009
        )
        history = []
        best = np.inf
        sample = torch.cat([data[:, :-3], data[:, -2:]], 1)
        sample[:, -1] += (boost - 1) * data[:, -3]
        for epoch in range(1, epochs + 1):
            net.train()
            for ids in torch.randperm(len(data)).split(2048):
                score = loss(net, sample[ids])
                opt.zero_grad(set_to_none=True)
                score.backward()
                torch.nn.utils.clip_grad_norm_(
                    net.parameters(), 1.0, error_if_nonfinite=True
                )
                opt.step()
            schedule.step()
            votes = predict(net.eval(), val[:, :cols])
            info = measure(votes, y, w)
            info.update(epoch=epoch, seconds=round(monotonic() - start, 2))
            history.append(info)
            if info["score"] < best:
                best = info["score"]
                chosen = epoch
                record(path, net)
            if epoch % 4 == 0 or epoch == 1:
                print(
                    s,
                    seed,
                    epoch,
                    info["critical_errors"],
                    round(info["score"], 5),
                    info["seconds"],
                    flush=True,
                )
        save_json(
            path.with_suffix(".json"),
            {
                "source": signature,
                "model": digest(path),
                "seed": seed,
                "columns": cols,
                "history": history,
                "epoch": chosen,
                "boost": boost,
            },
        )


def readout(root, s, k):
    path = readout_path(root, s, k)
    doc = read(path.with_suffix(".json"))
    if (
        doc["source"] != inputs(root, s)
        or doc["model"] != digest(path)
        or doc["boost"] != READOUTS[k]
    ):
        raise ValueError("different cell calibration")
    net = Calibrator(doc["columns"])
    with np.load(path, allow_pickle=False) as state:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in state.items()})
    return net.eval()


def combine(x, z, old, heads, method):
    r = torch.from_numpy(x)
    prior = np.stack([predict(net, r) for net in old], 2)
    value = {
        "prior": x[:, 0],
        "calibrated": prior.mean((1, 2)),
        "regression": prior[:, 1].mean(1),
        "classifier": prior[:, 0].mean(1),
        "average": 0.5 * (x[:, 0] + prior.mean((1, 2))),
    }[method]
    sites = torch.from_numpy(assemble(x, z))
    point = z.reshape(len(x), len(SEEDS), 3)[:, :, 1:].mean((1, 2)).clip(-15, 15)
    a, b = [predict(net, sites).mean(1) for net in heads]
    result = {
        "prior": value,
        "integral": point,
        "fusion": a,
        "guarded": b,
        "consensus": (value + a + b) / 3,
        "balanced": 0.50 * point + 0.25 * (a + value),
    }
    spread = np.std(np.stack([value, point, a, b]), 0) + 0.25 * prior.std((1, 2))
    return result, spread


def posterior(root, raw, tiles, modes=None):
    old = previous(root)
    base = [baseline(root, k) for k in OLD]
    grid = Grid(root)
    for s in LEVELS:
        nets = [integral(root, s, k) for k in SEEDS]
        heads = [readout(root, s, k) for k in READOUTS]
        keys = METHODS if modes is None else (modes[str(s)],)
        result = {k: [] for k in (*keys, "spread")}
        for pos in range(0, len(raw), BATCH):
            sl = slice(pos, pos + BATCH)
            p, idx, x = patches(root, grid, raw[sl], [t[sl] for t in tiles[s]], s)
            z = observations(nets, raw[sl], idx, s)
            if len(x):
                predictions, dispersion = combine(
                    x, z, base, heads, old["readout"][str(s)]
                )
            for key in keys:
                v = p.copy()
                if len(x):
                    v[idx] = predictions[key]
                result[key].append(v)
            v = np.zeros_like(p)
            if len(x):
                v[idx] = dispersion
            result["spread"].append(v)
        yield s, {k: np.concatenate(z) for k, z in result.items()}


def config(root):
    return {
        "readouts": {str(k): v for k, v in READOUTS.items()},
        "sources": {
            str(s): [
                inputs(root, s),
                *[digest(readout_path(root, s, k)) for k in READOUTS],
            ]
            for s in LEVELS
        },
        "methods": list(METHODS),
        "policies": list(POLICIES),
        "importance": IMPORTANCE,
        "budgets": list(BUDGETS),
    }


def choose(root):
    start = monotonic()
    rows, teacher, tiles = candidates(root, "cal_validation")
    raw = teacher.images(256)
    original = previous(root)
    selected = {}
    stats = {}
    maps = {}
    fail = []
    for s, pred in posterior(root, raw, tiles):
        r = {}
        target = teacher.images(s)
        idx = np.nonzero(np.abs(reduce_area(raw, s) - 127.5) <= 20)
        key = sensitive(windows(target, idx))
        details = {}
        for method in METHODS:
            level = pred[method]
            errors = evaluate(level, target)
            details[method] = errors
            changed, lost = map(int, errors.sum(0))
            ce = np.logaddexp(0, np.where(target[idx] >= 128, -level[idx], level[idx]))
            grade = (
                changed
                + IMPORTANCE * lost
                + 0.04 * float(ce[key].sum())
                + 0.004 * float(ce.sum())
            )
            r[method] = {
                "lost": lost,
                "changed": changed,
                "critical": float(ce[key].mean()),
                "score": grade,
                "loss": float(ce.sum() / len(rows)),
            }
        if any(
            original["validation"][str(s)][original["readout"][str(s)]][k]
            != r["prior"][k]
            for k in ("changed", "lost")
        ):
            raise ValueError("the prior control changed")
        best = min(r, key=lambda k: r[k]["score"])
        selected[str(s)] = best
        maps[s] = (pred[best], pred["spread"])
        fail.append(details[best])
        stats[str(s)] = r
        print(
            "validation",
            s,
            best,
            [(k, v["changed"], v["lost"]) for k, v in r.items()],
            round(monotonic() - start, 2),
            flush=True,
        )
    total = np.stack(fail, 1)
    risks = policies(matrix(maps), original["predictor"])
    costs = {}
    for name, level in risks.items():
        rank = ranking(level)
        score = 0
        for fraction in BUDGETS:
            active = rank >= round(fraction * len(rows))
            score += (1 + 4 * fraction**2) * sum(
                scale * np.any(active & (total[:, :, i] > 0), 1).sum()
                for i, scale in enumerate((1, IMPORTANCE))
            )
        costs[name] = float(score)
    choice = min(costs, key=costs.get)
    plan = {
        "winner": choice,
        "readout": selected,
        "validation": stats,
        "scores": costs,
        "config": config(root),
    }
    dst = root / "cells/selection.json"
    if dst.exists() and read(dst) != plan:
        raise ValueError("integral selection already frozen")
    save_json(dst, plan)
    print("selection", selected, choice, costs, flush=True)


def frozen(root):
    doc = read(root / "cells/selection.json")
    if (
        doc["config"] != config(root)
        or doc["winner"] not in POLICIES
        or set(doc["readout"]) != set(map(str, LEVELS))
        or not set(doc["readout"].values()) <= set(METHODS)
    ):
        raise ValueError("incompatible integration strategy")
    return doc


def infer(root, raw, tiles):
    plan = frozen(root)
    old = previous(root)
    mode = plan["readout"]
    result = {
        s: (v[mode[str(s)]], v["spread"]) for s, v in posterior(root, raw, tiles, mode)
    }
    values = policies(matrix(result), old["predictor"])[plan["winner"]]
    return {s: a for s, (a, _) in result.items()}, values, plan["winner"]


def request(root, raw):
    from repair import render_candidates

    paths, side, tiles, _ = render_candidates(root, raw)
    logit, values, _ = infer(root, raw, tiles)
    return ranking(values), values, (raw, logit, paths, side)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("task", choices=["select", *map(str, LEVELS)])
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--threads", type=int, default=1)
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    if a.task == "select":
        choose(a.root)
    else:
        train(a.root, int(a.task), a.epochs)

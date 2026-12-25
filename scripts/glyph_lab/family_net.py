"""Adapt coverage and small-grid signs to GJ without exposing a test identity.

Use a shared encoder with a separate Gothic input bit, initialized from the
IPAmj-paired Bunsen weight estimators. Neither training nor checkpoint
selection sees the intermediate master at 550.
"""

import argparse
import copy
from pathlib import Path
from time import monotonic

import master_low
import master_net
import numpy as np
import torch
from comparison import read
from critical import RING, sensitive, windows
from family_data import SEED, SELECT, STYLE, TRAIN, open_family, partition
from metrics import save_json
from omission_data import FOLDS
from phase import record
from prepare import digest

SIDES = (256, 24, 48)
DRAW = (*TRAIN, 300, 700, STYLE, STYLE)
STEPS = 4400
EPOCHS = 8


def path_for(root, fold, s):
    return root / f"family/{fold}/model-{s}.npz"


def stamp(root, fold, s):
    base = (
        master_net.path_for(root, True)
        if s == 256
        else master_low.path_for(root, s, True)
    )
    return {
        "source": digest(root / "family/data.json"),
        "parent": digest(base),
        "draw": list(DRAW),
        "seed": SEED + s + fold,
        "fold": fold,
        "side": s,
        "validation": list(SELECT),
    }


def network(root, s):
    if s == 256:
        old = master_net.load(root, True)
        net = master_net.Calibrate(old.first.out_channels, style_condition=True)
        name = "first.weight"
    elif s in (24, 48):
        old = master_low.load(root, s, True)
        net = master_low.Small(s, old.net[0].out_channels, style_condition=True)
        name = "head.0.weight"
    else:
        raise ValueError("unsupported family model")
    weights = old.state_dict()
    x = weights[name]
    weights[name] = torch.cat((x, torch.zeros_like(x[:, :1])), 1)
    net.load_state_dict(weights)
    return net.to(memory_format=torch.channels_last)


def load(root, fold, s):
    path = path_for(root, fold, s)
    info = read(path.with_suffix(".json"))
    if info["source"] != stamp(root, fold, s) or info["model"] != digest(path):
        raise ValueError("inconsistent family model")
    net = network(root, s)
    with np.load(path, allow_pickle=False) as data:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in data.items()})
    return net.eval()


def patches(data, train, rng, batch=20, radius=28):
    _, source, anchors, truth, _, _ = data
    ids = rng.choice(train, batch)
    w = rng.choice(DRAW, batch)
    y, x = rng.integers(0, 129 - radius, (2, batch))
    # Draw half the patches near a supervised boundary or terminal. Do not
    # use the answer to select validation or test windows.
    for j in range(batch // 2):
        a = truth[w[j]][128][ids[j]]
        edges = np.nonzero((a > 8) & (a < 246))
        if not len(edges[0]):
            continue
        pos = int(rng.integers(len(edges[0])))
        shift = rng.integers(radius // 4, 3 * radius // 4, 2)
        y[j], x[j] = np.clip([edges[0][pos], edges[1][pos]] - shift, 0, 128 - radius)

    def cut(get, scale):
        out = np.stack(
            [
                get(i, k)[
                    a * scale : (a + radius) * scale, b * scale : (b + radius) * scale
                ]
                for i, k, a, b in zip(ids, w, y, x, strict=True)
            ]
        )
        return torch.from_numpy(out[:, None]).float() / 255.0

    return (
        cut(lambda i, k: source[i], 2),
        cut(lambda i, k: anchors[k][i], 2),
        torch.from_numpy(w).float(),
        cut(lambda i, k: truth[k][256][i], 2),
        cut(lambda i, k: truth[k][128][i], 1),
    )


@torch.inference_mode()
def measure_high(net, data, val):
    _, source, anchors, truth, _, _ = data
    results = []
    for w in SELECT:
        rows = val[:64]
        pred, logit, small = master_net.predict(net, source[rows], anchors[w][rows], w)
        cost = np.abs(truth[w][256][rows].astype(np.int16) - pred).mean()
        bce = 0
        risk = 0
        for s, level in [(256, logit), (128, small)]:
            actual = truth[w][s][rows]
            entropy = np.logaddexp(0, np.where(actual >= 128, -level, level))
            bce += float(entropy.mean())
            # Include both confident misses and uncertain, non-simple sites.
            idx = np.nonzero((actual >= 128) != (level >= 0))
            sites = windows(actual, idx)
            isolated = (sites[:, 4] >= 128) & (sites[:, RING] < 128).all(1)
            risk += (sensitive(sites).sum() + 4 * isolated.sum()) / len(rows)
        results.append([float(cost), bce, float(risk)])
    terms = np.mean(results, axis=0)
    return {"scores": results, "grade": float(terms @ [1.0, 14.0, 0.045])}


def fine(data, net, train, val, dest, rng, steps, start):
    ema = copy.deepcopy(net).eval().requires_grad_(False)
    opt = torch.optim.AdamW(net.parameters(), lr=0.00045)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, eta_min=0.000035)
    history = []
    best = np.inf
    for step in range(steps + 1):
        if step:
            x, b, w, high, low = patches(data, train, rng)
            out = net(x, b, w)
            loss = master_net.objective(out, high, low)
            loss = (
                loss
                + 0.24 * master_net.critical_loss(out[1], high)
                + 0.21 * master_net.critical_loss(out[2], low)
            )
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
            schedule.step()
            with torch.no_grad():
                for p, q in zip(net.parameters(), ema.parameters(), strict=True):
                    q.lerp_(p, max(0.015, 2.0 / (step + 1)))
        if step % 800 == 0 or step in (200, steps):
            score = measure_high(ema, data, val)
            entry = {**score, "step": step, "seconds": round(monotonic() - start, 2)}
            history.append(entry)
            if entry["grade"] < best:
                best = entry["grade"]
                record(dest, ema)
            print(
                dest.parent.name,
                256,
                step,
                entry["seconds"],
                round(entry["grade"], 5),
                np.round(entry["scores"], 4).tolist(),
                flush=True,
            )
    return history


def planes(data, s, ids, training, rng):
    _, source, anchors, truth, _, _ = data
    groups = []
    for w in TRAIN if training else SELECT:
        for j in range(0, len(ids), 40):
            rows = ids[j : j + 40]
            x, idx, _ = master_low.features(source[rows], anchors[w][rows], s, w)
            k = truth[w][s][rows]
            patch = windows(k, idx)
            flag = sensitive(patch)
            isolated = (patch[:, 4] >= 128) & (patch[:, RING] < 128).all(1)
            weight = (1.0 + 1.7 * flag + 3.0 * isolated).astype(np.float32)
            take = slice(None)
            if training and len(flag) > len(rows) * 72:
                take = rng.choice(len(flag), size=len(rows) * 72, replace=False)
            groups.append(tuple(arr[take] for arr in (*x, weight, k[idx])))
    return [
        torch.from_numpy(np.concatenate(items)) for items in zip(*groups, strict=True)
    ]


def small(data, s, net, train, val, dest, rng, epochs, start):
    table = planes(data, s, train, True, rng)
    valid = planes(data, s, val[:200], False, rng)
    print(dest.parent.name, s, "patches", len(table[0]), len(valid[0]), flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=0.00062)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00005)
    history = []
    best = np.inf
    for epoch in range(epochs + 1):
        if epoch:
            net.train()
            for idx in torch.randperm(len(table[0])).split(768):
                if len(idx) < 2:
                    continue
                *x, wt, y = [torch.index_select(v, 0, idx) for v in table]
                loss = master_low.objective(net(*x), y.float(), wt)
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(
                    net.parameters(), 1.0, error_if_nonfinite=True
                )
                opt.step()
            schedule.step()
        net.eval()
        y = valid[-1].numpy()
        mu, sigma = master_low.predict(net, [x.numpy() for x in valid[:-2]])
        logit = (mu - 127.5) / sigma
        wt = valid[-2].numpy()
        e = np.logaddexp(0, np.where(y >= 128, -logit, logit))
        err = (y >= 128) != (logit >= 0)
        score = float(np.mean(e * wt))
        entry = {
            "grade": score,
            "epoch": epoch,
            "seconds": round(monotonic() - start, 2),
            "errors": int(err.sum()),
            "important": int(err[wt > 1].sum()),
            "loss": float(e.mean()),
        }
        history.append(entry)
        if score < best:
            best = score
            record(dest, net)
        print(
            dest.parent.name,
            s,
            epoch,
            entry["seconds"],
            entry["errors"],
            entry["important"],
            round(score, 6),
            flush=True,
        )
    return history


def train(root, data, fold, s, steps=STEPS, epochs=EPOCHS):
    if 550 in (*TRAIN, *SELECT, *DRAW):
        raise ValueError(
            "intermediate weight cannot be used for training or calibration"
        )
    start = monotonic()
    config = stamp(root, fold, s)
    rng = np.random.default_rng(config["seed"])
    torch.manual_seed(config["seed"])
    ids, val, test = partition(data[-1], fold)
    val = rng.permutation(val)
    path = path_for(root, fold, s)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    net = network(root, s)
    if s == 256:
        history = fine(data, net, ids, val, path, rng, steps, start)
    else:
        history = small(data, s, net, ids, val, path, rng, epochs, start)
    chosen = min(range(len(history)), key=lambda j: history[j]["grade"])
    save_json(
        path.with_suffix(".json"),
        {
            "source": config,
            "model": digest(path),
            "history": history,
            "chosen": chosen,
            "counts": list(map(len, (ids, val, test))),
            "torch": str(torch.__version__),
            "threads": torch.get_num_threads(),
        },
    )
    load(root, fold, s)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    ap.add_argument("--sizes", type=int, nargs="+", choices=SIDES, default=SIDES)
    ap.add_argument("--threads", type=int, default=1)
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    data = open_family(a.root)
    for f in a.folds:
        for s in a.sizes:
            train(a.root, data, f, s)

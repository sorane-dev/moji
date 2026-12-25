"""Adapt the MJ observation model to a known raster source with separate peers.

The frozen reader, its two heads and 214 input-only measurements are available
from one 512px crop. Fit both a regularized correction on these signals and
a low-rate fine-tuning of the existing models. Only labelled peer training
tiles can update weights. Select blends on whole validation glyphs. The
runtime needs model files and digests, never a glyph name or a target mask.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from confidence import IMPORTANCE, evaluate
from confidence_net import Calibrator, loss, measure, predict
from critical import RING, sensitive, windows
from fidelity import Master
from highres import ACGJM
from large_input import QUERY, SIDE
from large_input_fit import impose
from metrics import save_json
from phase import record
from prepare import digest
from rescan_net import HEADS, Reader
from rescan_net import load as pretrained
from rescan_sites import CHANNELS
from scale_data import teach
from torch import nn
from transfer_data import GROUP, batches, encode

LABEL = "peer1"
SEEDS = (741371, 741373)
MODES = ("tune", "residual")
VIEWS = ("prior", "tune", "residual", "ensemble")
WEIGHTS = (0.25, 0.5, 0.75, 1.0)
EPOCHS = 14
BATCH = 768


def signed(fields, s, n):
    ink = np.unpackbits(fields[f"bits{s}"], count=n * s * s).reshape(n, s, s)
    return np.where(ink, 15.0, -15.0).astype(np.float32)


def features(fields, s):
    inputs = fields[f"x{s}"].astype(np.float32)
    prior = fields[f"z{s}"]
    if inputs.shape != (len(prior), CHANNELS) or prior.shape[1] != 3:
        raise ValueError("unexpected peer signals")
    return np.column_stack([prior, inputs])


def samples(root, part):
    if part not in ("fit", "validation"):
        raise ValueError("only training and calibration characters have labels")
    groups = {s: [] for s in QUERY}
    val = {s: [] for s in QUERY}
    for j, block, _, fields in batches(root, part):
        teacher = Master(ACGJM, [{"id": v} for v in block])
        for s in QUERY:
            idx = fields[f"idx{s}"].astype(np.int32)
            target = teach(teacher, s)
            y = windows(target, tuple(idx))
            isolated = (y[:, RING] < 128).all(1) & (y[:, 4] >= 128)
            x = features(fields, s)
            groups[s].append(np.column_stack([x, y[:, 4], sensitive(y), isolated]))
            if part == "validation":
                idx[0] += j
                val[s].append((signed(fields, s, len(block)), idx, target))
    arrays = {s: torch.from_numpy(np.concatenate(v)) for s, v in groups.items()}
    if part == "validation":
        for s, v in val.items():
            grid, idx, target = zip(*v, strict=True)
            coordinates = tuple(np.concatenate(idx, 1))
            answer = np.concatenate(target)
            if not np.array_equal(answer[coordinates], arrays[s][:, -3].numpy()):
                raise ValueError("peer validation ordering")
            val[s] = (np.concatenate(grid), coordinates, answer)
    return arrays, val


class Correction(Calibrator):
    def __init__(self):
        super().__init__(CHANNELS + 3)
        self.model = nn.Sequential(
            nn.Linear(CHANNELS + 3, 64),
            nn.SiLU(),
            nn.Dropout(0.16),
            nn.Linear(64, 32),
            nn.SiLU(),
            nn.Linear(32, 3),
        )
        # Begin close to the observation model, preserving its uncertainty.
        nn.init.zeros_(self.model[-1].weight)
        nn.init.zeros_(self.model[-1].bias)


def model_path(root, s, method, k):
    return root / GROUP / f"{s}-{method}-{k}.npz"


def setup(root, s):
    return {
        "s": s,
        "seeds": list(SEEDS),
        "batch": BATCH,
        "epochs": EPOCHS,
        "heads": list(HEADS),
        "parent": digest(root / f"rescan/plan-{s}.json"),
        "sources": [
            digest(root / GROUP / part / "inputs/index.json")
            for part in ("fit", "validation")
        ],
        "width": CHANNELS + 3,
        "format": 1,
    }


def columns(method):
    if method not in MODES:
        raise ValueError("unknown adaptation")
    return 3 if method == "tune" else 0


def fit(root, s, method, k, train, val):
    name = model_path(root, s, method, k)
    if name.exists():
        raise FileExistsError(name)
    start = monotonic()
    seed = SEEDS[k]
    torch.manual_seed(seed + s)
    tune = method == "tune"
    net = pretrained(root, s, HEADS[k]) if tune else Correction()
    lr = 0.00019 if tune else 0.0024
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=0.05)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        opt, EPOCHS, eta_min=lr * 0.07
    )
    left = columns(method)
    x = train[:, left:-1].contiguous()
    if k:
        x[:, -1] += 4 * train[:, -1]
    target = val[:, -3].numpy()
    critical = val[:, -2].numpy() > 0
    history = []
    best = np.inf
    for epoch in range(1, EPOCHS + 1):
        net.train()
        for indices in torch.randperm(len(x)).split(BATCH):
            cost = loss(net, x[indices])
            opt.zero_grad(set_to_none=True)
            cost.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        schedule.step()
        stats = measure(predict(net.eval(), val[:, left:-3]), target, critical)
        # Critical pixels are sparse, particularly on the largest grids.
        value = stats["loss"] + 0.12 * stats["critical_loss"]
        history.append({**stats, "objective": value})
        if value < best:
            best = value
            chosen = epoch
            record(name, net)
    save_json(
        name.with_suffix(".json"),
        {
            "settings": setup(root, s),
            "method": method,
            "seed": seed,
            "history": history,
            "chosen": chosen,
            "sites": len(train),
            "weights": digest(name),
        },
    )
    print(
        s,
        method,
        seed,
        len(train),
        chosen,
        round(best, 5),
        round(monotonic() - start, 2),
        flush=True,
    )


def restore(root, s, method, k):
    path = model_path(root, s, method, k)
    m = read(path.with_suffix(".json"))
    if (
        m["settings"] != setup(root, s)
        or m["seed"] != SEEDS[k]
        or m["method"] != method
        or m["weights"] != digest(path)
    ):
        raise ValueError("stale peer observation model")
    net = Calibrator(CHANNELS) if method == "tune" else Correction()
    with np.load(path, allow_pickle=False) as arrays:
        net.load_state_dict({key: torch.from_numpy(v) for key, v in arrays.items()})
    return net.eval()


def heads(root, s):
    return {m: [restore(root, s, m, k) for k in range(len(SEEDS))] for m in MODES}


def estimates(x, models):
    if x.shape[1] != CHANNELS + 3:
        raise ValueError("wrong peer input")
    output = {"prior": x[:, 0].numpy()}
    for m, nets in models.items():
        output[m] = np.mean(
            [predict(net, x[:, columns(m) :]).mean(1) for net in nets], axis=0
        )
    output["ensemble"] = 0.5 * (output["tune"] + output["residual"])
    return output


def blend(choices, view, weight):
    return (1.0 - weight) * choices["prior"] + weight * choices[view]


def signature(root, s):
    return {
        "setup": setup(root, s),
        "views": list(VIEWS),
        "weights": list(WEIGHTS),
        "heads": [
            digest(model_path(root, s, m, k).with_suffix(".json"))
            for m in MODES
            for k in range(len(SEEDS))
        ],
    }


def winner(table):
    expected = [
        (name, w) for name in VIEWS for w in ((0.0,) if name == "prior" else WEIGHTS)
    ]
    if [(r["view"], r["weight"]) for r in table] != expected:
        raise ValueError("incomplete peer validation")
    prior = table[0]
    eligible = [
        r
        for r in table
        if r["lost"] <= prior["lost"] and r["changed"] <= prior["changed"]
    ]
    return min(eligible, key=lambda r: r["grade"])


def select(root, s, val, validation):
    z, idx, target = validation
    y = val[:, -3].numpy()
    critical = val[:, -2].numpy() > 0
    options = estimates(val[:, :-3], heads(root, s))
    table = []
    for view in VIEWS:
        for weight in (0.0,) if view == "prior" else WEIGHTS:
            logits = blend(options, view, weight)
            z[idx] = logits
            changed, lost = map(int, evaluate(z, target).sum(0))
            stats = measure(logits[:, None], y, critical)
            score = (
                changed
                + IMPORTANCE * lost
                + 0.04 * stats["critical_loss"] * critical.sum()
                + 0.004 * stats["loss"] * len(y)
            )
            table.append(
                {
                    "view": view,
                    "weight": weight,
                    "changed": changed,
                    "lost": lost,
                    "stats": stats,
                    "grade": float(score),
                }
            )
    choice = winner(table)
    print(
        s,
        "choice",
        choice["view"],
        choice["weight"],
        [
            (
                v["changed"],
                v["lost"],
                v["stats"]["errors"],
                v["stats"]["critical_errors"],
            )
            for v in (table[0], choice)
        ],
        flush=True,
    )
    save_json(
        root / GROUP / f"plan-{s}.json",
        {"inputs": signature(root, s), "table": table, "best": choice},
    )


def plan(root, *, create=False):
    choices = {}
    for s in QUERY:
        record = read(root / GROUP / f"plan-{s}.json")
        if record["inputs"] != signature(root, s) or record["best"] != winner(
            record["table"]
        ):
            raise ValueError("changed peer policy")
        choices[str(s)] = record["best"]
    doc = {
        "winner": LABEL,
        "profiles": {LABEL: [SIDE]},
        "inputs": [SIDE],
        "choices": choices,
        "base": digest(root / "rescan/selection.json"),
        "levels": {str(s): digest(root / GROUP / f"plan-{s}.json") for s in QUERY},
    }
    p = root / GROUP / "selection.json"
    if create:
        if p.exists():
            raise FileExistsError(p)
        save_json(p, doc)
    if read(p) != doc:
        raise ValueError("changed peer selection")
    return {int(k): v for k, v in choices.items()}, digest(p)


def compute(fields, s, n, models, action):
    z = signed(fields, s, n)
    idx = tuple(fields[f"idx{s}"])
    x = torch.from_numpy(features(fields, s))
    options = estimates(x, models)
    z[idx] = blend(options, action["view"], action["weight"])
    return z, options


class Peer(Reader):
    def __init__(self, root):
        super().__init__(root)
        self.policy, self.token = plan(root)
        self.adapters = {s: heads(root, s) for s in QUERY}

    def observations(self, fields, raw, *, prior=False):
        out = {SIDE: raw}
        for s in QUERY:
            z, _ = compute(fields, s, len(raw), self.adapters[s], self.policy[s])
            if prior:
                z[tuple(fields[f"idx{s}"])] = fields[f"z{s}"][:, 0]
            out[s] = impose(fields[f"gray{s}"], z)
        return out

    def outputs(self, raw, batch):
        return self.observations(encode(self, batch, raw), raw)


def train(root):
    fitset, _ = samples(root, "fit")
    validation, inputs = samples(root, "validation")
    for s in QUERY:
        for method in MODES:
            for k in range(len(SEEDS)):
                p = model_path(root, s, method, k)
                if not p.with_suffix(".json").exists():
                    fit(root, s, method, k, fitset[s], validation[s])
                restore(root, s, method, k)
        select(root, s, validation[s], inputs[s])
    return plan(root, create=True)[1]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    torch.set_num_threads(1)
    print(train(p.parse_args().root))

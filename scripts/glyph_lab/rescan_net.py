"""Calibrate a raster readout with residuals of two independently compiled views."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from confidence import IMPORTANCE, evaluate
from confidence_net import Calibrator, loss, measure, predict
from fidelity import Master
from fusion_net import Fusion
from highres import IPAMJ
from large_input import QUERY, SIDE
from large_input_fit import impose
from metrics import save_json
from phase import record
from prepare import digest
from rescan import probes
from rescan_data import GROUP, ROWS, sources
from rescan_sites import CHANNELS, select, tensors
from scale_data import teach

HEADS = (59133, 59137)
EPOCHS = 21
BATCH = 1560
BOOST = 4.0
VIEWS = ("previous", "calibrated", "rare", "mean", "cautious")
LABEL = "rescan1"


def config(root, s):
    return {
        "s": s,
        "heads": list(HEADS),
        "batch": BATCH,
        "epochs": EPOCHS,
        "size": CHANNELS,
        "boost": BOOST,
        "index": [digest(root / GROUP / p / "observations/index.json") for p in ROWS],
    }


def filename(root, s, seed):
    return root / GROUP / f"read-{s}-{seed}.npz"


def fit(root, s, seed, training, validation):
    target = filename(root, s, seed)
    if target.exists():
        raise FileExistsError(target)
    started = monotonic()
    torch.manual_seed(seed + s)
    net = Calibrator(CHANNELS)
    history = []
    optim = torch.optim.AdamW(net.parameters(), lr=0.0019, weight_decay=0.02)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optim, EPOCHS, eta_min=0.000075
    )
    best = np.inf
    for epoch in range(EPOCHS):
        net.train()
        for ids in torch.randperm(len(training)).split(BATCH):
            data = training[ids]
            sample = data[:, :-1].contiguous()
            if seed == HEADS[1]:
                sample[:, -1] += data[:, -1] * BOOST
            cost = loss(net, sample)
            optim.zero_grad(set_to_none=True)
            cost.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            optim.step()
        scheduler.step()
        observed = measure(
            predict(net.eval(), validation[:, :CHANNELS]),
            validation[:, CHANNELS].numpy(),
            validation[:, CHANNELS + 1].numpy() > 0,
        )
        history.append(observed)
        if observed["score"] < best:
            best = observed["score"]
            chosen = epoch + 1
            record(target, net)
        if epoch % 5 == 0:
            print(
                s,
                seed,
                epoch + 1,
                round(best, 5),
                observed["critical_errors"],
                round(monotonic() - started, 1),
                flush=True,
            )
    save_json(
        target.with_suffix(".json"),
        {
            "inputs": config(root, s),
            "seed": seed,
            "model": digest(target),
            "history": history,
            "chosen": chosen,
            "sites": len(training),
        },
    )


def load(root, s, seed):
    path = filename(root, s, seed)
    state = read(path.with_suffix(".json"))
    if (
        state["model"] != digest(path)
        or state["inputs"] != config(root, s)
        or state["seed"] != seed
    ):
        raise ValueError("changed refit")
    model = Calibrator(CHANNELS)
    with np.load(path, allow_pickle=False) as z:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in z.items()})
    return model.eval()


def estimates(features, nets):
    prev = features[:, 0].numpy()
    a, b = [predict(net, features).mean(1) for net in nets]
    avg = (a + b) * 0.5
    return {
        "previous": prev,
        "calibrated": a,
        "rare": b,
        "mean": avg,
        "cautious": 0.5 * (avg + prev),
    }


def signature(root, s):
    return {
        "fit": config(root, s),
        "models": [digest(filename(root, s, k)) for k in HEADS],
    }


def train(root, s):
    validation, (initial, idx) = tensors(root, "cal_validation", s)
    train_data, _ = tensors(root, "cal_train", s)
    for key in HEADS:
        fit(root, s, key, train_data, validation)
    answers = teach(Master(IPAMJ, sources(root, "cal_validation")[0]), s)
    y = validation[:, CHANNELS].numpy()
    if not np.array_equal(y, answers[idx]):
        raise ValueError("misaligned validation labels")
    priors = estimates(validation[:, :CHANNELS], [load(root, s, k) for k in HEADS])
    bands = {}
    sensitive = validation[:, CHANNELS + 1].numpy() > 0
    for key, logit in priors.items():
        baseline = initial.astype(np.float32) - 0.5
        baseline[idx] = logit
        e = evaluate(baseline, answers)
        changed, lost = map(int, e.sum(0))
        probs = measure(logit[:, None], y, sensitive)
        grade = (
            changed
            + IMPORTANCE * lost
            + 0.04 * probs["critical_loss"] * sensitive.sum()
            + 0.004 * probs["loss"] * len(y)
        )
        bands[key] = {
            "changed": changed,
            "lost": lost,
            "likelihood": probs,
            "grade": float(grade),
        }
    key = min(VIEWS, key=lambda k: bands[k]["grade"])
    save_json(
        root / GROUP / f"plan-{s}.json",
        {"config": signature(root, s), "validation": bands, "view": key},
    )
    print(
        s,
        key,
        [
            (r["changed"], r["lost"], round(r["likelihood"]["critical_loss"], 5))
            for r in bands.values()
        ],
        flush=True,
    )


def mode(root, s):
    result = read(root / GROUP / f"plan-{s}.json")
    if result["config"] != signature(root, s) or result["view"] != min(
        VIEWS, key=lambda k: result["validation"][k]["grade"]
    ):
        raise ValueError("wrong selection")
    return result["view"]


def plan(root, *, create=False):
    choices = {str(s): mode(root, s) for s in QUERY}
    meta = {
        "base": digest(root / "single/mj/selection.json"),
        "plans": {str(s): digest(root / GROUP / f"plan-{s}.json") for s in QUERY},
        "winner": LABEL,
        "choices": choices,
        "inputs": [SIDE],
        "profiles": {LABEL: [SIDE]},
    }
    target = root / GROUP / "selection.json"
    if create:
        if target.exists():
            raise FileExistsError(target)
        save_json(target, meta)
    if read(target) != meta:
        raise ValueError("wrong rescan plan")
    return choices, digest(target)


class Reader:
    def __init__(self, root):
        self.views, self.token = plan(root)
        self.fusion = Fusion(root)
        self.heads = {s: [load(root, s, k) for k in HEADS] for s in QUERY}

    def outputs(self, raw, batch):
        if len(raw) != len(batch["paths"]):
            raise ValueError("unpaired rescan batch")
        simulated = probes(batch)
        out = {SIDE: raw}
        for s in QUERY:
            z, g, idx, x = select(self.fusion, raw, simulated, s)
            tensor = torch.from_numpy(x.astype("<f2").astype(np.float32))
            z[idx] = estimates(tensor, self.heads[s])[self.views[str(s)]]
            out[s] = impose(g, z)
        return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("level", choices=(*map(str, QUERY), "select"))
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.level == "select":
        print(plan(a.root, create=True))
    else:
        train(a.root, int(a.level))

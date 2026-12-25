"""Choose the contribution of a high-detail image model on MJ validation.

Reconstruct validation logits from cached single-image predictions. The
micro model is queried only at uncertain sites selected by the existing
reader. For stable replay, use the same packed features in both paths.
"""

import argparse
import tempfile
from pathlib import Path

import numpy as np
import torch
from comparison import read
from confidence import IMPORTANCE, evaluate
from confidence_net import measure
from fidelity import Master
from highres import IPAMJ
from large_input import QUERY, SIDE
from large_input_fit import impose
from metrics import save_json
from micro_data import GROUP, SMALL, crops, exact
from micro_fragments import EXE, extract, unpack
from micro_net import SEEDS, Groups, path, predictions, read_model
from prepare import digest
from rescan import probes
from rescan_data import sources
from rescan_net import HEADS, Reader, estimates, load, mode
from rescan_sites import CHANNELS, select, tensors
from scale_data import teach

LABEL = "micro1"
WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0)
KEYS = (*SEEDS, "both")


def samples(raw, idx, s):
    tile, pos = crops(raw, idx, s)
    integral = exact(tile, pos, s)
    points = np.column_stack([pos, integral, np.zeros((len(pos), 2))]).astype("<f4")
    # Deliberately omit reference coverage, component labels and identity.
    with tempfile.TemporaryDirectory() as name:
        p = Path(name)
        tile.tofile(p / "patches")
        points.tofile(p / "queries")
        extract(p / "patches", p / "queries", s, p)
        x, count = unpack(p, s, len(pos))
        return Groups((x.copy(), count, (integral - 128.0)[:, None]))


def logits(model, examples):
    y = predictions(model, examples)
    if not np.isfinite(y).all():
        raise ValueError("invalid predictions")
    return 0.5 * (y[:, 1] + y[:, 2])


def side(root, s):
    return {
        "grid": s,
        "prior": digest(root / f"rescan/plan-{s}.json"),
        "tool": digest(EXE),
        "weights": list(WEIGHTS),
        "models": {k: digest(path(root, s, k).with_suffix(".json")) for k in SEEDS},
    }


def blend(z, model, weight):
    if weight == 0:
        return z
    return z * (1.0 - weight) + model * weight


def test(root, s):
    validation, (initial, idx) = tensors(root, "cal_validation", s)
    baseline = estimates(validation[:, :CHANNELS], [load(root, s, k) for k in HEADS])[
        mode(root, s)
    ]
    teacher = Master(IPAMJ, sources(root, "cal_validation")[0])
    examples = samples(teach(teacher, SIDE), idx, s)
    options = {k: logits(read_model(root, s, k), examples) for k in SEEDS}
    options["both"] = np.mean(list(options.values()), 0)
    target = teach(teacher, s)
    y = validation[:, CHANNELS].numpy()
    if not np.array_equal(target[idx], y):
        raise ValueError("misaligned observations")
    critical = validation[:, CHANNELS + 1].numpy() > 0
    scores = []
    for key, alternative in options.items():
        for weight in WEIGHTS:
            if weight == 0 and scores:
                continue
            value = blend(baseline, alternative, weight)
            z = initial.astype(np.float32) - 0.5
            z[idx] = value
            changed, lost = map(int, evaluate(z, target).sum(0))
            stats = measure(value[:, None], y, critical)
            # Include proper scores to distinguish ties on rare events.
            grade = (
                changed
                + IMPORTANCE * lost
                + 0.04 * stats["critical_loss"] * critical.sum()
                + 0.004 * stats["loss"] * len(y)
            )
            item = {
                "view": key,
                "weight": weight,
                "changed": changed,
                "lost": lost,
                "grade": float(grade),
                "sites": stats,
            }
            scores.append(item)
            print(
                s,
                key,
                weight,
                changed,
                lost,
                stats["critical_errors"],
                round(grade, 2),
                flush=True,
            )
    best = min(scores, key=lambda v: v["grade"])
    save_json(
        root / GROUP / f"plan-{s}.json",
        {"data": side(root, s), "table": scores, "choice": best},
    )


def policy(root, s):
    record = read(root / GROUP / f"plan-{s}.json")
    if record["data"] != side(root, s) or record["choice"] != min(
        record["table"], key=lambda v: v["grade"]
    ):
        raise ValueError("unexpected micro validation")
    return record["choice"]


def plan(root, *, save=False):
    options = {str(s): policy(root, s) for s in SMALL}
    data = {
        "winner": LABEL,
        "profiles": {LABEL: [SIDE]},
        "inputs": [SIDE],
        "choices": options,
        "base": digest(root / "rescan/selection.json"),
        "levels": {str(s): digest(root / GROUP / f"plan-{s}.json") for s in SMALL},
    }
    p = root / GROUP / "selection.json"
    if save:
        save_json(p, data)
    if read(p) != data:
        raise ValueError("changed level policy")
    return {int(k): v for k, v in options.items()}, digest(p)


class Micro(Reader):
    def __init__(self, root):
        super().__init__(root)
        self.options, self.token = plan(root)
        self.nets = {
            s: [read_model(root, s, k) for k in SEEDS if row["view"] in ("both", k)]
            for s, row in self.options.items()
            if row["weight"]
        }

    def outputs(self, raw, batch):
        if len(raw) != len(batch["paths"]):
            raise ValueError("unpaired single input")
        generated = probes(batch)
        out = {SIDE: raw}
        for s in QUERY:
            z, gray, idx, x = select(self.fusion, raw, generated, s)
            if len(x):
                values = estimates(
                    torch.from_numpy(x.astype("<f2").astype(np.float32)), self.heads[s]
                )[self.views[str(s)]]
                if s in self.nets:
                    data = samples(raw, idx, s)
                    detail = np.mean(
                        [logits(net, data) for net in self.nets[s]], axis=0
                    )
                    values = blend(values, detail, self.options[s]["weight"])
                z[idx] = values
            out[s] = impose(gray, z)
        return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=(*map(str, SMALL), "select"))
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.action == "select":
        print(plan(a.root, save=True))
    else:
        test(a.root, int(a.action))

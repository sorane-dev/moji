"""Build reproducible packets for a second pass over horizontal strokes."""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
import torch

from blocks import load_weights
from sources import ROOT, hash_of
from tip_matrix import Matrix
from tip_net import restore
from tip_parallel import Bank, data, reference_shapes, to_torch
from tip_compare import Cast
from tip_prior import Context
from tip_serif import Rise, Case, Panels, decode, rise
from tip_serif_train import source_pairs


def load_rise(folder):
    config = json.loads((folder / "config.json").read_text())
    return load_weights(Rise(**config["network"]), folder / "model.safetensors", "cpu")


@torch.inference_mode()
def write(root, scope, cast=None):
    base = root / "nibs"
    m = Matrix(root)
    dest = base / "serif-rows"
    dest.mkdir(exist_ok=True)
    train = scope == "train"
    h = data(root, scope)
    t = h["tags"]
    bank = Bank(h, "cpu")
    net, config = restore(base / "paired")
    assert config["basis"] == m.stamp
    model = Context(net, root, 1.5)
    first = load_rise(base / "serif")
    single = load_rise(base / "serif-one")
    panel = Panels(h, m).sample()
    support = to_torch(panel, "cpu")
    shapes = reference_shapes(root, h)
    keys = ["paired", "serif", "serif-one"]
    metadata = {k: hash_of(base / k / "model.safetensors") for k in keys}
    metadata["data"] = hash_of(base / "exchange" / (scope + ".npz"))
    for mode in ["parallel"] if train else ["parallel", "same", "kage"]:
        live = mode == "kage"
        if train:
            pair = source_pairs(h)
        else:
            sub = base / ("transfer-held" if scope == "held" else "transfer-dev")
            with np.load(sub / f"{scope}-{mode}.npz") as z:
                horizontal = t[z["pairs"][:, 1], 4] == 0
                pair = z["pairs"][horizontal]
                cached = z["paired@1.5-code"][horizontal]
        a, b = pair.T
        target = t[b, 0]
        case = Case(h, "cpu", cast if live else None)
        f = (cast.feat if live else h["features"])[a]
        state = case.x[a, :16].numpy()
        codes = []
        predicted = []
        for start in range(0, len(a), 768):
            sl = slice(start, start + 768)
            p = torch.tensor(pair[sl])
            x, s, ref = case.assemble(p, support)
            if train:
                query, _ = bank.batch(p)
                codes.append(model.encode(query, bank.refs)[1].numpy())
            predicted.append(torch.stack([first(x, s, ref), single(x, s, ref)], 1).numpy())
        proposed = np.concatenate(predicted).clip(0, 150)
        codes = np.concatenate(codes) if train else cached
        peaks = []
        for i in range(0, len(a), 8192):
            sl = slice(i, i + 8192)
            peaks.append(rise(decode(m, codes[sl], f[sl]), f[sl, 3]))
        peak = np.concatenate(peaks)
        ids, inv = np.unique(b, return_inverse=True)
        pos = inv.reshape(-1).astype(np.int32)
        goal = shapes[ids]
        goal_f = h["features"][ids]
        truth = rise(goal, goal_f[:, 3])[pos]
        fields = dict(
            pair=pair,
            hand=target,
            features=f,
            state=state,
            panels=panel,
            code=codes,
            peak=peak,
            prediction=proposed,
            goal=goal,
            goalFeatures=goal_f,
            goalIndex=pos,
            truth=truth,
            chars=t[b, 2],
        )
        print(
            scope,
            mode,
            len(a),
            "paired, median, grouped, independent",
            np.abs(truth[:, None] - np.c_[peak, panel[target, 0], proposed]).mean(0).round(4),
            flush=True,
        )
        path = dest / f"{scope}-{mode}.npz"
        np.savez(path, **fields)
        path.with_suffix(".json").write_text(
            json.dumps(dict(metadata, sha=hash_of(path)), indent=1) + "\n"
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument(
        "--scopes",
        nargs="+",
        choices=["train", "dev", "valid", "held"],
        default=["train", "dev", "valid"],
    )
    o = p.parse_args()
    torch.set_num_threads(o.threads)
    c = Cast(o.root) if set(o.scopes) != {"train"} else None
    for scope in o.scopes:
        write(o.root, scope, c)

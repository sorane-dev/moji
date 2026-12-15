"""Evaluate cross-letter transfer and verify the portable predictor."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import torch

from blocks import load_weights
from cap_task import Tasks, DEVREF, FOLDER, VALID, QUERY, KREF
from cap_infer import Artist
from cap_net import KINDS, Terminals
from panel_context import write, read_json
from train_caps import batch
from sources import ROOT, hash_of


def stats(y, t):
    d = (y - t).reshape(len(y), -1, 2)
    return np.column_stack(
        (
            np.mean(d**2, (1, 2)),
            np.mean(np.diff(d, axis=1) ** 2, (1, 2)),
            np.mean(np.linalg.norm(d, axis=-1), axis=1),
        )
    )


@torch.inference_mode()
def evaluate(root, kinds):
    task = Tasks(root)
    dest = root / FOLDER
    np.savez_compressed(dest / "scale.npz", center=task.center, scale=task.sigma)
    methods = ["equal", "nearest", *kinds]
    stamp = {}
    networks = {}
    artists = {k: Artist(root, k, task) for k in methods}
    for k in kinds:
        cfg = read_json(dest / k / "config.json")
        assert cfg["source"] == task.sha
        networks[k] = load_weights(
            Terminals(**cfg["params"]), dest / k / "model.safetensors", "cpu"
        )
        stamp[k] = artists[k].sha
    diff = {k: 0.0 for k in kinds}
    result = {}
    for tag, letters, refs in [
        ("validation", VALID, DEVREF),
        ("query", QUERY, KREF),
        ("four", QUERY, "ウへきル"),
    ]:
        groups = {}
        n = 0
        for j, ex in enumerate(task.evaluate(letters, refs)):
            q, k, m, t = ex
            q, k, t = q[0], k[0], t[0]
            n += len(q)
            x = task.raw[q]
            z = task.raw[k]
            cases = {"keep": x[:, 22:]}
            for name, model in artists.items():
                pred, w = model.predict(x, z, m[0])
                cases[name] = pred
                if j % 9 == 0 and name in networks:
                    data, a, b, mask, c = batch(ex, torch.from_numpy(task.x))
                    values, attn, stay = networks[name](data[: -len(t)], a, b, mask)
                    output = values[0].numpy() * 0.1 + task.center[22:]
                    vote = torch.cat([attn, stay], 2)[0].numpy()
                    diff[name] = max(
                        diff[name],
                        float(np.abs(pred - output).max()),
                        float(np.abs(vote - w).max()),
                    )
                pick = w.argmax(1)
                cases[name + "_one"] = np.vstack([z[:, 22:], x[:, 22:]])[
                    np.where(pick == len(k), len(k) + np.arange(len(q)), pick)
                ]
            for name, value in cases.items():
                groups.setdefault(name, []).append(stats(value, task.raw[t, 22:]))
        summaries = {name: np.vstack(v).mean(0).tolist() for name, v in groups.items()}
        result[tag] = dict(cases=n, refs=refs, letters=letters, results=summaries)
        print(tag, n, flush=True)
        for key, row in summaries.items():
            print(key, np.round(row, 6), flush=True)
    print("parity", diff, flush=True)
    assert max(diff.values()) < 2e-4
    write(
        dest / "evaluation.json",
        dict(
            data=task.sha,
            models=stamp,
            scales=hash_of(dest / "scale.npz"),
            parity=diff,
            measures=["mse", "slope", "distance"],
            tests=result,
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--kinds", choices=KINDS, nargs="+", default=list(KINDS))
    a = p.parse_args()
    torch.set_num_threads(1)
    evaluate(a.root, a.kinds)

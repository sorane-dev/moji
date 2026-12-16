"""Prepare the font holdouts and check fixed-size Rust inference against PyTorch."""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import hash_of

from . import HOME, divide
from .compositor import printed, unseen

SUITES = ("val", "test", "extra")


def prepare(out):
    for group in SUITES:
        folder = out / group
        folder.mkdir(exist_ok=True, parents=True)
        codes = unseen(group)[:, 1]
        printed(codes, "shippori").tofile(folder / "ink.bin")
        np.savetxt(folder / "omit", codes, fmt="%d")
        print(group, len(codes), hash_of(folder / "ink.bin"))


def check(out):
    from . import encoder, partition

    folder = out / "val"
    raw = [json.loads(t) for t in (folder / "ident.jsonl").read_text().splitlines()]
    if len(raw) != 8:
        raise ValueError("expected eight network probes")
    pics = np.fromfile(folder / "ink.bin", np.uint8).reshape(-1, 128, 128)[: len(raw)]
    if not np.array_equal(pics, printed(unseen("val")[: len(raw), 1], "shippori")):
        raise ValueError("wrong input")
    p, field = partition.infer(
        partition.restore(HOME / "split", "cpu"),
        np.stack([divide.evidence(i) for i in pics]),
    )
    diff = np.abs(p[:, 0] - np.array([v[0] for v in raw]))
    delta = np.abs(
        field.transpose(0, 2, 3, 1).reshape(len(raw), -1)
        - np.array([v[1] for v in raw])
    )
    segments = [
        list(divide.both(x, m))[int(u[0] < 0.5)]
        for u, x, m in zip(p, pics, field, strict=True)
    ]
    boxes = np.array([m[0] for m in segments])
    true = np.vstack([m[1] for m in segments])
    obs = [v for a in raw for v in a[2]]
    got = np.array([v[1] for v in obs], dtype="uint8").reshape(true.shape)
    distances = np.abs(true.astype(int) - got)
    ref = encoder.restore(HOME / "model", "cpu")
    features = np.array([v[2] for v in obs])
    matched = encoder.encode(ref, got)
    summary = {
        "inputs": len(pics),
        "axisError": float(diff.max()),
        "fieldMeanError": float(delta.mean()),
        "fieldMaxError": float(delta.max()),
        "maxBoxShift": int(
            abs(boxes.reshape(-1, 4) - np.array([v[0] for v in obs])).max()
        ),
        "meanPixelError": float(distances.mean()),
        "maxPixelError": int(distances.max()),
        "maxFeatureErrorSameCrop": float(abs(matched - features).max()),
        "minCosine": float((encoder.encode(ref, true) * features).sum(1).min()),
    }
    print(summary)
    if (
        summary["axisError"] > 0.01
        or summary["fieldMeanError"] > 0.001
        or summary["maxBoxShift"] != 0
        or summary["minCosine"] < 0.999
        or summary["maxFeatureErrorSameCrop"] > 0.001
    ):
        raise ValueError("network drift")
    (out / "network-check.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "check"])
    p.add_argument("out", type=Path)
    a = p.parse_args()
    (prepare if a.action == "prepare" else check)(a.out)

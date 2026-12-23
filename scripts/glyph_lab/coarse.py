"""Cross-fit stage one for supervised full-resolution refinement."""

import argparse
import json
from pathlib import Path

import numpy as np
from detail_eval import as128, double, infer, model
from highres import images
from metrics import save_json
from prepare import digest


def build(root, count):
    run = root / "detail"
    history = json.loads((run / "training.json").read_text())
    if len(history) != 10:
        raise ValueError("expected the complete 128px model")
    spec = model(run)
    path = root / "train"
    offset = max(r.get("offset", 0) + r["pairs"] for r in history)
    src = images(path, "src", 256)
    if not all(
        Path(r["input"]).resolve() == (path / "src128.raw").resolve()
        and Path(r["target"]).resolve() == (path / "dst128.raw").resolve()
        and r["initial"] is None
        and not r["guide"]
        for r in history
    ):
        raise ValueError("unexpected stage-one data")
    if count < 1 or offset + count > len(src):
        raise ValueError("not enough unseen training samples")
    # Unused rows remain zero so that paired raster files have exactly the
    # same offsets. The training entry point checks the range recorded below.
    target = path / "coarse256.raw"
    tmp = target.with_suffix(".tmp")
    out = np.memmap(tmp, mode="w+", dtype=np.uint8, shape=(len(src), 256, 256))
    for start in range(offset, offset + count, 2048):
        cut = slice(start, min(offset + count, start + 2048))
        out[cut] = double(infer(spec, as128(src[cut])))
        print(start, cut.stop, flush=True)
    out.flush()
    sha = digest(tmp)
    tmp.replace(target)
    save_json(
        target.with_suffix(".json"),
        {
            "spec": spec,
            "offset": offset,
            "count": count,
            "input": "src256.raw",
            "manifest": digest(path / "manifest.json"),
            "sha256": sha,
        },
    )


def verify(root, count):
    path = root / "train"
    meta = json.loads((path / "coarse256.json").read_text())
    if (
        meta.get("input") != "src256.raw"
        or meta["spec"] != model(root / "detail")
        or meta["manifest"] != digest(path / "manifest.json")
        or meta["sha256"] != digest(path / "coarse256.raw")
        or count > meta["count"]
        or count <= 0
    ):
        raise ValueError("invalid or stale coarse masks")
    print(meta["offset"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--count", type=int, default=16384)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    (verify if a.verify else build)(a.root, a.count)

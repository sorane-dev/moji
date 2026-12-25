"""Calibrate a shared coverage model with glyphs held out of the edge encoder."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from critical import sensitive, windows
from fidelity import Master
from grid_features import encode
from highres import IPAMJ
from metrics import save_json
from prepare import digest, split
from raster_proxy import master
from scale_data import INTERMEDIATE, TRAIN_SIZES, teach
from scale_net import load

OTHER = (
    17,
    19,
    21,
    25,
    29,
    31,
    34,
    38,
    42,
    46,
    54,
    58,
    60,
    68,
    92,
    116,
    152,
    176,
    200,
    216,
    220,
)
UNTOUCHED = (23, 27, 33, 37, 45, 53, 61, 73, 97, 131, 149, 181, 213)
SAMPLES = (*TRAIN_SIZES, *OTHER)


def source(root):
    archive = root / "scale/train/manifest.json"
    plan = read(archive)
    model = read(root / "scale/continuous.json")
    if (
        plan["training"] != digest(root / "train/manifest.json")
        or set(SAMPLES) & {*INTERMEDIATE, *UNTOUCHED}
        or plan["font"] != digest(IPAMJ)
        or model["model"] != digest(root / "scale/continuous.npz")
    ):
        raise ValueError("inconsistent sampling grids or teacher")
    return {
        "offset": plan["count"],
        "source": plan["training"],
        "encoder": model["model"],
        "font": plan["font"],
        "sizes": list(SAMPLES),
        "untrained": list(INTERMEDIATE),
        "untouched": list(UNTOUCHED),
    }


def dataset(root):
    start = monotonic()
    prior = source(root)
    model = load(root)
    rows = master(root, "train")[prior["offset"] :]
    if len(rows) < 1024 or any(split(r["radical"]) != "train" for r in rows):
        raise ValueError("insufficient independent training rows")
    dest = root / "grid/train"
    dest.mkdir(exist_ok=False, parents=True)
    rng = np.random.default_rng(46139)
    counts = {str(s): 0 for s in SAMPLES}
    # Cover the original decision grids more frequently, but never rely on
    # them for selection of a method for arbitrary unseen sizes.
    extras = tuple(s for s in SAMPLES if s not in (16, 20, 24, 28, 32, 48, 128))
    with (dest / "sites").open("xb") as items:
        for i in range(0, len(rows), 64):
            t = Master(IPAMJ, rows[i : i + 64])
            raw = t.images(256)
            sizes = (
                16,
                20,
                24,
                28,
                32,
                48,
                128,
                *rng.choice(extras, 9, replace=False).tolist(),
            )
            for s in sizes:
                x, idx, _ = encode(raw, s, model, limit=48, rng=rng)
                truth = teach(t, s)
                important = sensitive(windows(truth, idx))
                batch = np.column_stack([x, truth[idx], important]).astype(np.float32)
                if not np.isfinite(batch).all():
                    raise ValueError("invalid features")
                batch.tofile(items)
                counts[str(s)] += len(batch)
            if not i % 512:
                print(
                    "training rows",
                    i + len(t.ids),
                    sum(counts.values()),
                    round(monotonic() - start, 1),
                    flush=True,
                )
    save_json(
        dest / "manifest.json",
        {
            "prior": prior,
            "rows": len(rows),
            "sites": counts,
            "columns": batch.shape[1],
            "digest": digest(dest / "sites"),
            "seconds": round(monotonic() - start, 1),
        },
    )
    print(
        "total",
        len(rows),
        sum(counts.values()),
        batch.shape[1],
        round(monotonic() - start, 1),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    dataset(p.parse_args().root)

"""Cache image-only features before adding any target values."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from critical import RING, sensitive, windows
from fusion_net import Fusion
from large_input import QUERY, SIDE
from metrics import save_json
from prepare import digest
from rescan import TOLERANCE, measurements, probes
from rescan_data import GROUP, ROWS, batches, sources
from scale_data import teach

BAND = 10.0
CHANNELS = 214


def config(root, part):
    return {
        "sources": sources(root, part)[1],
        "scales": list(QUERY),
        "band": BAND,
        "channels": CHANNELS,
        "tolerance": TOLERANCE,
        "format": 1,
    }


def select(sensor, raw, generated, s):
    odds, gray, idx, x = measurements(sensor, raw, generated, s)
    keep = np.abs(odds[idx]) < BAND
    return odds, gray, tuple(c[keep] for c in idx), x[keep]


def cache(root, part):
    start = monotonic()
    dest = root / GROUP / part / "observations"
    dest.mkdir(exist_ok=True)
    setup = config(root, part)
    net = Fusion(root)
    stamps = []
    counts = {s: 0 for s in QUERY}
    for j, teacher, batch in batches(root, part):
        path = dest / f"{j:05d}.npz"
        meta = path.with_suffix(".json")
        triple = {
            "config": setup,
            "index": j,
            "seed": digest(dest.parent / "seed" / f"{j:05d}.gz"),
        }
        if path.exists() and meta.exists():
            record = read(meta)
            if record["source"] != triple or record["data"] != digest(path):
                raise ValueError("changed rescan features")
        else:
            raw = teach(teacher, SIDE)
            generated = probes(batch)
            saved = {}
            sample_counts = {}
            for s in QUERY:
                odds, _, idx, x = select(net, raw, generated, s)
                if x.shape[1] != CHANNELS:
                    raise ValueError("changed feature width")
                label = windows(teach(teacher, s), idx)
                isolated = (label[:, RING] < 128).all(1) & (label[:, 4] >= 128)
                saved[f"x{s}"] = x.astype("<f2")
                saved[f"y{s}"] = np.column_stack(
                    (label[:, 4], sensitive(label), isolated)
                ).astype(np.uint8)
                sample_counts[str(s)] = len(x)
                if part == "cal_validation":
                    saved[f"bits{s}"] = np.packbits(odds >= 0)
                    saved[f"idx{s}"] = np.stack(idx).astype("<i2")
            with path.open("xb") as f:
                np.savez(f, **saved)
            record = {"source": triple, "data": digest(path), "counts": sample_counts}
            save_json(meta, record)
        stamps.append(digest(meta))
        for s in QUERY:
            counts[s] += record["counts"][str(s)]
        if len(stamps) % 5 == 1 or j + len(teacher.ids) == ROWS[part]:
            print(
                part,
                j + len(teacher.ids),
                counts,
                round(monotonic() - start, 2),
                flush=True,
            )
    save_json(
        dest / "index.json",
        {
            "config": setup,
            "shards": stamps,
            "sites": {str(k): v for k, v in counts.items()},
        },
    )


def tensors(root, part, s):
    folder = root / GROUP / part / "observations"
    cfg = read(folder / "index.json")
    if cfg["config"] != config(root, part) or s not in QUERY:
        raise ValueError("invalid rescan cohort")
    x, y, bits, indices = [], [], [], []
    count = 0
    for j, t, b in batches(root, part):
        if j != count or len(t.ids) != len(b["paths"]):
            raise ValueError("misaligned rescan shard")
        p = folder / f"{j:05d}.npz"
        m = p.with_suffix(".json")
        if digest(m) != cfg["shards"][len(x)] or read(m)["data"] != digest(p):
            raise ValueError("changed rescan readouts")
        n = len(t.ids)
        with np.load(p, allow_pickle=False) as z:
            x.append(z[f"x{s}"])
            y.append(z[f"y{s}"])
            if part == "cal_validation":
                bits.append(
                    np.unpackbits(z[f"bits{s}"], count=n * s * s).reshape(n, s, s)
                )
                pos = z[f"idx{s}"].astype(int)
                pos[0] += j
                indices.append(pos)
        count += n
    if (
        count != ROWS[part]
        or sum(map(len, x)) != cfg["sites"][str(s)]
        or len(x) != len(cfg["shards"])
    ):
        raise ValueError("incomplete rescan cache")
    result = torch.from_numpy(
        np.column_stack([np.concatenate(x), np.concatenate(y)]).astype(np.float32)
    )
    validation = (
        (np.concatenate(bits), tuple(np.concatenate(indices, 1))) if bits else None
    )
    return result, validation


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=ROWS)
    a = p.parse_args()
    torch.set_num_threads(1)
    cache(a.root, a.part)

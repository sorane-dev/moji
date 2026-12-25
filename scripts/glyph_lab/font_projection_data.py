"""Recalibrate the multi-scale observer on separate same-source controls.

Fit uses the pre-existing peer training partition and its 512-only traces.
No measurements from the 2,709 GJ evaluation characters enter either cache.
Independent validation and training query sizes are disjoint from all of
the reported transfer and reserved size sets, including decimal phases.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from anchor_data import CAL, SEED, TRAIN, candidate_sites, capture
from comparison import read
from fidelity import Master
from highres import ACGJM
from large_input_net import Reader
from metrics import save_json
from prepare import digest
from projection_data import D, features, probes
from projection_seed import GROUP as PRIOR
from scale_collect import PANELS
from scale_data import teach
from transfer_data import GROUP as PARTITION
from transfer_data import batches, inventory

GROUP = "font-projection"
PARTS = ("fit", "validation")


def settings(root, part):
    if part not in PARTS:
        raise ValueError("no evaluation characters in the calibration cache")
    return {
        "partition": digest(root / PARTITION / "partition.json"),
        "observer": digest(root / PRIOR / "fit.json"),
        "traces": digest(root / PARTITION / part / "inputs/index.json"),
        "scales": list(PANELS),
        "sizes": list(TRAIN if part == "fit" else CAL),
        "width": D + 3,
        "seed": SEED,
        "format": 1,
    }


def build(root, part):
    start = monotonic()
    cfg = settings(root, part)
    folder = root / GROUP / part
    folder.mkdir(exist_ok=True, parents=True)
    meta = inventory(root)
    net = Reader(root)
    rng = np.random.default_rng(SEED)
    total = 0
    stamps = []
    for j, ids, paths, _ in batches(root, part):
        teacher = Master(ACGJM, [{"id": x} for x in ids])
        obs = {s: teach(teacher, s) for s in PANELS}
        if any(
            sha256(x.tobytes()).hexdigest() != meta["hashes"][i]
            for i, x in zip(ids, obs[512], strict=True)
        ):
            raise ValueError("different peer observation")
        cache = folder / f"{j:05d}.f16"
        record = cache.with_suffix(".json")
        spec = {"config": cfg, "from": j, "count": len(ids)}
        if not record.exists():
            grid = capture(obs)
            generated = probes(paths, tuple(cfg["sizes"]))
            tmp = cache.with_suffix(".tmp")
            with tmp.open("wb") as target:
                for s in cfg["sizes"]:
                    z = net.outputs(obs[512], s)[0].astype("<f2").astype(np.float32)
                    idx, around, fragile = candidate_sites(
                        z, s, rng=rng if part == "fit" else None
                    )
                    features0 = features(obs[512], z, grid, generated, s, idx, around)
                    # No labels or image identities are available in features0.
                    y = teach(teacher, s)[idx]
                    values = np.column_stack(
                        [features0, y, fragile, np.full(len(y), s, np.float16)]
                    )
                    values.astype("<f2").tofile(target)
            tmp.replace(cache)
            save_json(
                record,
                {
                    "origin": spec,
                    "checksum": digest(cache),
                    "state": rng.bit_generator.state,
                },
            )
        doc = read(record)
        if (
            doc["origin"] != spec
            or doc["checksum"] != digest(cache)
            or cache.stat().st_size % (2 * (D + 3))
        ):
            raise ValueError("stale projection cache")
        rng.bit_generator.state = doc["state"]
        total += cache.stat().st_size // (2 * (D + 3))
        stamps.append([cache.name, digest(record)])
        print(part, j + len(ids), total, round(monotonic() - start, 1), flush=True)
    with (folder / "all.tmp").open("wb") as output:
        for name, _ in stamps:
            output.write((folder / name).read_bytes())
    merged = folder / "all.f16"
    (folder / "all.tmp").replace(merged)
    save_json(
        folder / "index.json",
        {"settings": cfg, "files": stamps, "rows": total, "data": digest(merged)},
    )


def table(root, part):
    folder = root / GROUP / part
    meta = read(folder / "index.json")
    file = folder / "all.f16"
    if (
        meta["settings"] != settings(root, part)
        or meta["data"] != digest(file)
        or file.stat().st_size != 2 * meta["rows"] * (D + 3)
    ):
        raise ValueError("wrong size or stale training table")
    return np.memmap(file, "<f2", "c", shape=(meta["rows"], D + 3))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=PARTS)
    a = p.parse_args()
    torch.set_num_threads(1)
    build(a.root, a.part)

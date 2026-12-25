"""Domain calibration on a single aligned 512px image from the GJ peers.

Use the established 1/5 calibration group only. Retain a deterministic sample
of other peers for testing and never mix the 2,709 targets into training.
Deduplicate by the only input raster in addition to whole-program identity.
"""

import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from fidelity import Master
from highres import ACGJM
from large_input import QUERY, SIDE
from metrics import save_json
from peer_data import load
from prepare import digest
from rescan import probes
from rescan_data import WIDTH, proposal
from rescan_net import Reader, estimates
from rescan_net import plan as base
from rescan_sites import BAND, CHANNELS, select
from scale_data import teach
from single_precision import frozen

GROUP = "peer-image"
PARTS = ("fit", "validation", "independent", "gj")
HOLD = 1024
SEED = 894125
AUDIT_SEED = 1850591
AUDIT = "audit"
EXTRA = {AUDIT: AUDIT_SEED, "challenge": 5051967, "reserve": 7437791, "sealed": 7116889}


def partition_path(part):
    return f"{part}.json" if part in EXTRA else "partition.json"


def predecessor(part):
    steps = [None, *EXTRA]
    return steps[steps.index(part) - 1]


def specification(root):
    return {
        "teacher": digest(ACGJM),
        "peers": digest(root / "peer/manifest.json"),
        "gj": digest(root / "gj/manifest.json"),
        "seed": SEED,
        "hold": HOLD,
        "native": SIDE,
    }


def split(root):
    peer = load(root)
    current = read(root / "gj/manifest.json")["rows"]
    sets = {
        "gj": [r["id"] for r in current],
        "independent": [],
        "validation": [],
        "fit": [],
    }
    if len(sets["gj"]) != 2709:
        raise ValueError("wrong GJ candidate count")
    for r in peer:
        if r["partition"] == "cal":
            k = "validation" if int(r["id"][2:]) % 20 == 0 else "fit"
            sets[k].append(r["id"])
        elif r["partition"] == "test":
            sets["independent"].append(r["id"])
        else:
            raise ValueError("unexpected GJ peer partition")
    rng = np.random.default_rng(SEED)
    rng.shuffle(sets["independent"])
    retained = {}
    omitted = {}
    hashes = {}
    prior = {}
    for key, values in sets.items():
        ids = []
        teacher = Master(ACGJM, [{"id": v} for v in values])
        for j in range(0, len(values), WIDTH):
            group = type(
                "Block", (), {"face": teacher.face, "gids": teacher.gids[j : j + WIDTH]}
            )()
            for name, raw in zip(
                values[j : j + WIDTH], teach(group, SIDE), strict=True
            ):
                h = sha256(raw.tobytes()).hexdigest()
                if h in prior and key != "gj":
                    omitted[name] = prior[h]
                else:
                    prior[h] = name
                    ids.append(name)
                    hashes[name] = h
                if key == "independent" and len(ids) == HOLD:
                    break
            if key == "independent" and len(ids) == HOLD:
                break
        print(key, len(ids), len(values), flush=True)
        retained[key] = ids
    if len(set(hashes)) != sum(map(len, retained.values())):
        raise ValueError("identities reused")
    base = root / GROUP
    base.mkdir(exist_ok=True)
    save_json(
        base / "partition.json",
        {
            "config": specification(root),
            "ids": retained,
            "hashes": hashes,
            "duplicate_rasters": omitted,
        },
    )


def freeze_audit(root,part=AUDIT):
    """Reserve another untouched peer cohort after observing early failures."""
    if part not in EXTRA:
        raise ValueError('unknown additional group')
    parent = predecessor(part)
    d = inventory(root,parent)
    pool = [
        r["id"]
        for r in load(root)
        if r["partition"] == "test" and r["id"] not in d["hashes"]
    ]
    np.random.default_rng(EXTRA[part]).shuffle(pool)
    retained = []
    hashes = {}
    seen = set(d["hashes"].values())
    for i in range(0, len(pool), WIDTH):
        ids = pool[i : i + WIDTH]
        teacher = Master(ACGJM, [{"id": k} for k in ids])
        for name, ink in zip(ids, teach(teacher, SIDE), strict=True):
            token = sha256(ink.tobytes()).hexdigest()
            if token in seen:
                continue
            retained.append(name)
            hashes[name] = token
            seen.add(token)
            if len(retained) == HOLD:
                break
        if len(retained) == HOLD:
            break
    if len(retained) != HOLD:
        raise ValueError("not enough distinct controls")
    path = root / GROUP / partition_path(part)
    if path.exists():
        raise FileExistsError(path)
    save_json(
        path,
        {
            "parent": digest(root / GROUP / partition_path(parent)),
            "seed": EXTRA[part],
            "ids": retained,
            "hashes": hashes,
        },
    )
    print(part, len(retained), digest(path), flush=True)


def inventory(root, requested=None):
    d = read(root / GROUP / "partition.json")
    ids = d["ids"]
    table = read(root / "peer/manifest.json")["rows"]
    accepted = {r["id"]: r["partition"] for r in table}
    if (
        d["config"] != specification(root)
        or set(ids) != set(PARTS)
        or ids["gj"] != [r["id"] for r in read(root / "gj/manifest.json")["rows"]]
        or not all(ids[k] for k in PARTS)
        or len(ids["independent"]) != HOLD
    ):
        raise ValueError("wrong domain calibration data")
    previous = set()
    for part in PARTS[::-1]:
        group = {d["hashes"][name] for name in ids[part]}
        if previous & group or part != "gj" and len(group) != len(ids[part]):
            raise ValueError("raster leakage")
        previous |= group
        if part != "gj":
            for name in ids[part]:
                test = accepted[name] == "test"
                if (
                    test != (part == "independent")
                    or not test
                    and (int(name[2:]) % 20 == 0) != (part == "validation")
                ):
                    raise ValueError("reference cohort changed")
    for part, seed in EXTRA.items():
        if requested not in EXTRA:
            break
        extra = read(root / GROUP / partition_path(part))
        if (
            extra["parent"] != digest(root / GROUP / partition_path(predecessor(part)))
            or extra["seed"] != seed
            or len(extra["ids"]) != HOLD
            or set(extra["ids"]) != set(extra["hashes"])
            or any(accepted.get(k) != "test" for k in extra["ids"])
            or set(extra["ids"]) & set(d["hashes"])
            or set(extra["hashes"].values()) & previous
            or len(set(extra["hashes"].values())) != HOLD
        ):
            raise ValueError("new audit leaked or changed")
        ids[part] = extra["ids"]
        d["hashes"].update(extra["hashes"])
        previous.update(extra["hashes"].values())
        if requested == part:
            break
    return d


def config(root, part=None):
    partition = partition_path(part)
    return {
        "partition": digest(root / GROUP / partition),
        "parent": base(root)[1],
        "method": frozen(root, "mj"),
        "band": BAND,
        "batch": WIDTH,
        "sizes": list(QUERY),
        "layout": 1,
        "columns": CHANNELS,
    }


def encode(reader, batch, raw):
    generated = probes(batch)
    result = {}
    for s in QUERY:
        z, gray, idx, x = select(reader.fusion, raw, generated, s)
        fields = x.astype("<f2")
        outputs = estimates(
            torch.from_numpy(fields.astype(np.float32)), reader.heads[s]
        )
        score = outputs[reader.views[str(s)]]
        z[idx] = score
        result[f"bits{s}"] = np.packbits(z >= 0)
        result[f"idx{s}"] = np.stack(idx).astype("<i2")
        result[f"x{s}"] = fields
        result[f"z{s}"] = np.column_stack(
            [score, outputs["calibrated"], outputs["rare"]]
        ).astype("<f4")
        result[f"gray{s}"] = gray
    return result


def build(root, part):
    start = monotonic()
    data = inventory(root, part)
    spec = config(root, part)
    ids = data["ids"][part]
    reader = Reader(root)
    folder = root / GROUP / part / "inputs"
    folder.mkdir(exist_ok=True, parents=True)
    stamps = []
    for j in range(0, len(ids), WIDTH):
        block = ids[j : j + WIDTH]
        path = folder / f"{j:05d}.npz"
        record = path.with_suffix(".json")
        curves = path.with_suffix(".gz")
        if not record.exists():
            raw = teach(Master(ACGJM, [{"id": name} for name in block]), SIDE)
            if [sha256(r.tobytes()).hexdigest() for r in raw] != [
                data["hashes"][n] for n in block
            ]:
                raise ValueError("changed single-image input")
            trace = proposal(root, raw, method=spec["method"])
            fields = encode(reader, trace, raw)
            with gzip.open(curves, "wt", compresslevel=2) as h:
                json.dump(trace, h)
            np.savez_compressed(path, **fields)
            save_json(
                record,
                {
                    "config": spec,
                    "ids": block,
                    "paths": digest(curves),
                    "input": digest(path),
                },
            )
        if read(record) != {
            "config": spec,
            "ids": block,
            "paths": digest(curves),
            "input": digest(path),
        }:
            raise ValueError("changed image-only feature block")
        stamps.append(digest(record))
        if not j % (WIDTH * 4) or j + WIDTH >= len(ids):
            print(
                part,
                j + len(block),
                len(ids),
                round(monotonic() - start, 2),
                flush=True,
            )
    save_json(folder / "index.json", {"config": spec, "part": part, "shards": stamps})


def batches(root, part):
    data = inventory(root, part)
    spec = config(root, part)
    ids = data["ids"][part]
    folder = root / GROUP / part / "inputs"
    idx = read(folder / "index.json")
    if idx["config"] != spec or idx["part"] != part:
        raise ValueError("stale GJ image data")
    for j, token in zip(range(0, len(ids), WIDTH), idx["shards"], strict=True):
        block = ids[j : j + WIDTH]
        path = folder / f"{j:05d}.npz"
        curves = path.with_suffix(".gz")
        record = path.with_suffix(".json")
        if digest(record) != token or read(record) != {
            "config": spec,
            "ids": block,
            "input": digest(path),
            "paths": digest(curves),
        }:
            raise ValueError("changed feature block")
        with gzip.open(curves, "rt") as h:
            trace = json.load(h)
        with np.load(path, allow_pickle=False) as f:
            yield j, block, trace, {k: f[k] for k in f.files}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("phase", choices=("split", "freeze", *EXTRA, *PARTS))
    p.add_argument("--hold", choices=EXTRA, default=AUDIT)
    args = p.parse_args()
    torch.set_num_threads(1)
    if args.phase == "split":
        split(args.root)
    elif args.phase == "freeze":
        freeze_audit(args.root,args.hold)
    else:
        build(args.root, args.phase)

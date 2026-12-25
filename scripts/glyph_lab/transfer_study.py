"""Evaluate frozen peer adapters on 512-only reconstructions and blind controls."""

import argparse
from hashlib import sha256
from pathlib import Path
from time import monotonic

import torch
from comparison import read
from fidelity import Master
from fusion_study import store
from highres import ACGJM
from large_input import SIDE
from large_input_study import verify
from metrics import save_json
from precision import SIZE
from prepare import digest
from qa_data import load
from quality import SIZES
from rescan_net import LABEL as PRIOR
from rescan_net import plan as settings
from rescan_study import study
from scale_data import teach
from single_precision import frozen, readout
from transfer_data import EXTRA, GROUP, batches, inventory, partition_path
from transfer_net import LABEL, Peer


def cohort(root, part):
    if part == "gj":
        _, teacher, order = load(root, part)
    elif part in ("validation", "independent", *EXTRA):
        ids = inventory(root, part)["ids"][part]
        teacher = Master(ACGJM, [{"id": name} for name in ids])
        order = digest(
            root / GROUP / partition_path(part)
        )
    else:
        raise ValueError("invalid comparison cohort")
    return teacher, order


def comparison(before, after, field):
    if before["ordering"] != after["ordering"]:
        raise ValueError("different comparison cohorts")

    def failures(report):
        sizes = report["heldout"]
        if field == "five":
            return set(sizes["extra"]["changed"]["512"]) | {
                r["id"] for r in report["rows"] if not r["pass"]
            }
        return set().union(*sizes[field]["changed"].values())

    a, b = failures(before), failures(after)
    return {
        "before_fail": len(a),
        "after_fail": len(b),
        "recovered": sorted(a - b),
        "regressed": sorted(b - a),
    }


def cached(root, part):
    start = monotonic()
    teacher, order = cohort(root, part)
    dest = root / GROUP / part
    reader = Peer(root)
    method = frozen(root, "mj")
    keys = (LABEL,) if part == "gj" else (PRIOR, LABEL)
    results = {k: ({"side": SIZE, "paths": []}, [], []) for k in keys}
    hashes = inventory(root, part)["hashes"]
    # Read the image at the source scale again. Smaller sizes are collected
    # only after all vector outputs have been compiled and frozen.
    raw = teach(teacher, SIDE)
    for j, ids, batch, fields in batches(root, part):
        obs = raw[j : j + len(ids)]
        if ids != teacher.ids[j : j + len(ids)] or any(
            sha256(r.tobytes()).hexdigest() != hashes[v]
            for v, r in zip(ids, obs, strict=True)
        ):
            raise ValueError("misaligned or substituted input image")
        for key in keys:
            goals = reader.observations(fields, obs, prior=key == PRIOR)
            out, moves, risk = readout(batch, goals, "mj", method)
            group, edits, cost = results[key]
            group["paths"].extend(out["paths"])
            edits.extend(moves.tolist())
            cost.extend(risk.tolist())
        if not j % 320 or j + len(ids) == len(raw):
            print(
                part, j + len(ids), len(raw), round(monotonic() - start, 2), flush=True
            )
    del raw
    for k, (group, _, _) in results.items():
        store(dest, k, group)
    targets = {s: teach(teacher, s) for s in SIZES}
    audit = {}
    for k, (group, edits, cost) in results.items():
        token = settings(root)[1] if k == PRIOR else reader.token
        audit[k] = verify(
            root,
            part,
            k,
            teacher,
            order,
            token,
            group,
            edits,
            cost,
            targets,
            group=GROUP,
            measured_sizes=(SIDE,),
            render_domain="mj",
        )
        print(part, k, audit[k], round(monotonic() - start, 2), flush=True)
    base = root / "rescan/gj" if part == "gj" else dest
    before = read(base / f"{PRIOR}.json")
    if before["selection"] != settings(root)[1]:
        raise ValueError("stale comparison model")
    after = read(dest / f"{LABEL}.json")
    paired = {
        k: comparison(before, after, k)
        for k in ("five", "untrained", "untouched", "low", "extra")
    }
    save_json(
        dest / "summary.json",
        {
            "ordering": order,
            "selection": reader.token,
            "results": audit,
            "paired": paired,
        },
    )
    print(
        part,
        {k: (len(r["recovered"]), len(r["regressed"])) for k, r in paired.items()},
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "parts",
        nargs="+",
        choices=("validation", "independent", "gj", "cal_test", "ivs", *EXTRA),
    )
    args = p.parse_args()
    torch.set_num_threads(1)
    for part in args.parts:
        if part in ("cal_test", "ivs"):
            study(args.root, part, reader_class=Peer, group=GROUP, label=LABEL)
        else:
            cached(args.root, part)

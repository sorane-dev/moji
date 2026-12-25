"""Separate a conventional reconstruction from the winding diagnostic."""

import argparse
import gzip
import json
from pathlib import Path

from adaptive_study import acquire
from comparison import read
from metrics import save_json
from outline_lattice import BASE_MARGIN, REFITS, RESTARTS, SOLVER_STEPS, SPANS, refine
from precision import PROFILES
from precision_study import audit
from precision_study import plan as previous
from prepare import digest
from qa_data import load

MODES = {"lattice13": "precise13", "signed13": "precise13", "signed10": "precise10"}


def config(root):
    return {
        "prior": previous(root),
        "winner": "lattice",
        "spans": list(SPANS),
        "steps": SOLVER_STEPS,
        "refits": REFITS,
        "margins": list(BASE_MARGIN),
        "restarts": RESTARTS,
        "profiles": MODES,
        "diagnostic": ["signed13", "signed10"],
    }


def plan(root, create=False):
    path = root / "lattice/selection.json"
    if create and not path.exists():
        path.parent.mkdir(exist_ok=True)
        save_json(path, config(root))
    if read(path) != config(root):
        raise ValueError("changed discrete fitting plan")
    return digest(path)


def retry(root, batch, incoming, events, fetch, mode):
    if (
        mode not in MODES
        or any(b["side"] != 2048 for b in (batch, incoming))
        or len(batch["paths"]) != len(incoming["paths"])
    ):
        raise ValueError("unexpected format for lattice projection")
    paths = batch["paths"].copy()
    edits = {}
    details = {}
    for i, prior in events.items():
        if not 0 <= i < len(paths):
            raise ValueError("incorrect failure index")
        if prior != "unresolved":
            continue
        t = fetch(i)
        if set(t) != set(PROFILES[MODES[mode]]):
            raise ValueError("wrong lattice coverage")
        paths[i], edits[i], details[i] = refine(
            paths[i], incoming["paths"][i], t, diagnostic=mode.startswith("signed")
        )
    return {"side": batch["side"], "paths": paths}, edits, details


def revisions(root, part, mode):
    selection = plan(root)
    _, teacher, signature = load(root, part)
    prev = MODES[mode]
    base = root / "precision" / part
    dest = root / "lattice" / part
    dest.mkdir(parents=True, exist_ok=True)
    trace = read(base / f"{prev}-moves.json")
    key = base / f"{prev}.json.gz"
    if (
        trace["selection"] != previous(root)
        or trace["ordering"] != signature
        or trace["paths"] != digest(key)
    ):
        raise ValueError("inconsistent input")
    with gzip.open(key, "rt") as f:
        batch = json.load(f)
    with gzip.open(root / "scale4" / part / "selected.json.gz", "rt") as f:
        incoming = json.load(f)
    events = {teacher.ids.index(k): v for k, v in trace["events"].items()}

    def fetch(i):
        return acquire(teacher, {s: [i] for s in PROFILES[prev]})

    result, edits, details = retry(root, batch, incoming, events, fetch, mode)
    moved = []
    for i, rule in edits.items():
        modified = batch["paths"][i] != result["paths"][i]
        if modified != (rule in ("projected", "mixed-winding")):
            raise ValueError("inconsistent edits")
        k = teacher.ids[i]
        if modified:
            moved.append(k)
            trace["correction"][i] = 2000 if rule == "projected" else 3000
        print(part, mode, k, rule, str(details[i])[:110], flush=True)
    out = dest / f"{mode}.json.gz"
    with gzip.open(out, "wt", compresslevel=1) as f:
        json.dump(result, f)
    save_json(
        dest / f"{mode}-moves.json",
        {
            "selection": selection,
            "paths": digest(out),
            "ordering": signature,
            "events": {teacher.ids[i]: e for i, e in edits.items()},
            "details": {teacher.ids[i]: v for i, v in details.items()},
            "correction": trace["correction"],
            "moved": moved,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("task", choices=["prepare", "retry", "audit"])
    p.add_argument("--parts", nargs="+", default=["gj", "ivs", "scale_gj"])
    p.add_argument("--profiles", nargs="+", choices=MODES, default=list(MODES))
    a = p.parse_args()
    if a.task == "prepare":
        plan(a.root, True)
    else:
        for label in a.profiles:
            for name in a.parts:
                if a.task == "retry":
                    revisions(a.root, name, label)
                else:
                    audit(
                        a.root,
                        name,
                        label,
                        source="precision",
                        parent=MODES[label],
                        selection=plan(a.root),
                    )

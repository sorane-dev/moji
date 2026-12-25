"""Retry observed failures only, then independently re-render the entire CFF."""

import argparse
import gzip
import json
import tempfile
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive_study import acquire
from collect_study import BUDGETS, query, retain
from comparison import read
from contours import issue_counts
from cross_size import EXTRA, GRID, more_sizes
from metrics import save_json
from outline import compile_otf
from precision import ANGLES, MARGINS, PROFILES, ROUNDS, model, retry
from prepare import digest
from qa_data import load
from quality import SIZES, compare
from scale_collect import LIMIT
from scale_data import INTERMEDIATE
from scale_requests import frozen
from scale_sensors import SMALL

PREVIOUS = {"precise10": "ten", "precise13": "all"}


def configuration(root):
    frozen(root)
    model(root)
    return {
        "prior": digest(root / "collect/selection.json"),
        "grid": GRID,
        "winner": "retry",
        "inputs": {k: list(v) for k, v in PROFILES.items()},
        "limit": LIMIT,
        "angles": list(map(list, ANGLES)),
        "margins": list(MARGINS),
        "rounds": ROUNDS,
        "network": digest(root / "edge512.npz"),
        "training": digest(root / "train/manifest.json"),
    }


def prepare(root):
    dest = root / "precision/selection.json"
    dest.parent.mkdir(exist_ok=True)
    cfg = configuration(root)
    if dest.exists() and read(dest) != cfg:
        raise ValueError("changed precision trial")
    save_json(dest, cfg)


def plan(root):
    path = root / "precision/selection.json"
    if read(path) != configuration(root):
        raise ValueError("changed native plan")
    return digest(path)


def revisions(root, part, profile):
    start = monotonic()
    policy = plan(root)
    prev = PREVIOUS[profile]
    folder = root / "collect" / part
    dest = root / "precision" / part
    dest.mkdir(parents=True, exist_ok=True)
    _meta, teacher, signature = load(root, part)
    old = read(folder / f"{prev}.json")
    if (
        old["ordering"] != signature
        or old["selection"] != read(root / "precision/selection.json")["prior"]
        or teacher.ids != [r["id"] for r in old["rows"]]
    ):
        raise ValueError("wrong base proof")
    with gzip.open(folder / f"{prev}.json.gz", "rt") as f:
        batch = json.load(f)
    with gzip.open(root / "scale4" / part / "selected.json.gz", "rt") as f:
        incoming = json.load(f)
    # acquisition_misses uses only requested sizes. The same IDs are available
    # to specimen.py from the solver's nonzero-cost list.
    needs = read(folder / "summary.json")["results"][prev]["acquisition_misses"]
    ids = [teacher.ids.index(k) for k in needs]

    def fetch(i):
        return acquire(teacher, {s: np.array([i]) for s in PROFILES[profile]})

    changed = {}

    def detail(i):
        value = fetch(i)
        print(profile, part, "retry", i, round(monotonic() - start, 1), flush=True)
        return value

    revised, events = retry(root, batch, incoming, ids, detail)
    moved = []
    modes = old["correction"].copy()
    for i, state in events.items():
        modified = batch["paths"][i] != revised["paths"][i]
        if modified != (state not in ("unresolved", "original")):
            raise ValueError("retry status no longer matches path")
        if modified:
            moved.append(teacher.ids[i])
            modes[i] = 1000
        changed[teacher.ids[i]] = state
    print(
        part,
        profile,
        "resolved",
        len(moved),
        "/",
        len(ids),
        "before full verification",
        changed,
        flush=True,
    )
    with gzip.open(dest / f"{profile}.json.gz", "wt", compresslevel=1) as f:
        json.dump(revised, f)
    save_json(
        dest / f"{profile}-moves.json",
        {
            "events": changed,
            "selection": policy,
            "ordering": signature,
            "correction": modes,
            "moved": moved,
            "paths": digest(dest / f"{profile}.json.gz"),
        },
    )


def audit(root, part, profile, *, source="collect", parent=None, selection=None):
    legacy = source == "collect"
    policy = plan(root) if legacy else selection
    prev = (
        "all"
        if source in ("lattice", "display")
        else PREVIOUS[profile if legacy else parent]
    )
    dest = (
        root
        / {
            "collect": "precision",
            "precision": "lattice",
            "lattice": "display",
            "display": "press",
        }[source]
        / part
    )
    meta, teacher, signature = load(root, part)
    trace = read(dest / f"{profile}-moves.json")
    path = dest / f"{profile}.json.gz"
    if (
        trace["selection"] != policy
        or trace["ordering"] != signature
        or trace["paths"] != digest(path)
    ):
        raise ValueError("unrecognized retry decision")
    with gzip.open(path, "rt") as f:
        batch = json.load(f)
    method = read(root / "scale4/selection.json")["winner"]
    original = read(root / "scale4" / part / f"{method}.json")["rows"]
    old = (
        read(root / "collect" / part / "summary.json")["results"][prev]
        if legacy
        else read(root / source / part / f"{parent}-summary.json")
    )
    untouched = np.array([k not in trace["moved"] for k in teacher.ids])
    req = query(teacher.ids, BUDGETS[prev])
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        font = Path(tmp) / "check.otf"
        masks, size, over = compile_otf(
            batch,
            SIZES,
            font_args=["--upem", str(GRID), "--no-simplify"],
            font_output=font,
        )
        reference = {s: teacher.images(s) for s in SIZES}
        report = issue_counts(compare(reference, masks, over, teacher.ids))
        if report["passed"] != len(meta) or any(
            r["id"] != q["id"] or r["256"]["iou"] < q["256"]["iou"] - LIMIT - 1e-10
            for r, q in zip(report["rows"], original, strict=True)
        ):
            raise ValueError("changed primary fidelity or structure")
        report.update(
            correction=trace["correction"],
            ordering=signature,
            grid=GRID,
            bytes=size,
            selection=policy,
        )
        for s, a in masks.items():
            base = np.memmap(
                root / source / part / f"{prev if legacy else parent}-{s}.raw",
                np.uint8,
                "r",
                shape=a.shape,
            )
            if not np.array_equal(a[untouched], base[untouched]):
                raise ValueError("unrelated glyph changed")
            a.tofile(dest / f"{profile}-{s}.raw")
        save_json(dest / f"{profile}.json", report)
        extra = more_sizes(teacher, font, teacher.ids, EXTRA)
        small = more_sizes(teacher, font, teacher.ids, SMALL)
        result = retain(report, extra, small, req, teacher.ids, meta)
        expected = set(old["acquisition_misses"]) - set(trace["moved"])
        if set(result["acquisition_misses"]) != expected:
            raise ValueError("wrong recovery count")
        unseen = more_sizes(teacher, font, teacher.ids, INTERMEDIATE)
        result.update(
            native=report["sizes"]["256"]["iou"],
            untrained=unseen["passed"],
            bytes=size,
            prior=old["all"],
            recovered=len(old["acquisition_misses"])
            - len(result["acquisition_misses"]),
        )
        save_json(dest / f"{profile}-aux.json", {"extra": extra, "small": small})
        # One separate summary per profile also supports independent concurrent evaluation.
        save_json(dest / f"{profile}-transfer.json", unseen)
        save_json(dest / f"{profile}-summary.json", result)
        print(
            part,
            profile,
            result["all"],
            result.get("cursive"),
            result["acquisition_misses"],
            result["untrained"],
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("task", choices=["prepare", "retry", "audit"])
    p.add_argument("--parts", nargs="+", default=["ivs", "scale_gj", "gj"])
    p.add_argument("--profiles", choices=PROFILES, nargs="+", default=list(PROFILES))
    a = p.parse_args()
    if a.task == "prepare":
        prepare(a.root)
    else:
        for name in a.profiles:
            for group in a.parts:
                (revisions if a.task == "retry" else audit)(a.root, group, name)

"""Conventional-winding fallback based solely on the pixels supplied.

A 512 trace can leave a disputed small region or an outline that FreeType
cannot display at large sizes. Retry just those glyphs from a 256 seed and
rank the two compiled alternatives on the original observations.
"""

import argparse
from pathlib import Path

import numpy as np
from adaptive_study import acquire
from display_fit import LARGE, renders
from display_fit import retry as display
from lattice_study import retry as refine
from metrics import save_json
from polish import likeness
from precision import SIZE, measure, retry
from qa_data import load
from quality import SIZES, metrics
from scale_collect import AUX, PANELS, correct
from scale_study import project


def alternate(root, observed):
    if set(observed) != set(PANELS) or any(
        x.shape != (1, s, s) for s, x in observed.items()
    ):
        raise ValueError("one complete set of observations required")
    primary = {s: observed[s] for s in SIZES}
    incoming, _, _ = project(root, "scale4", primary)
    requested = {s: np.arange(1) for s in AUX}
    batch, _, cost = correct(
        incoming, primary, requested, {s: observed[s] for s in AUX}
    )

    def fetch(_):
        return observed

    batch, events = retry(root, batch, incoming, np.flatnonzero(cost), fetch)
    batch, _, _ = refine(root, batch, incoming, events, fetch, "lattice13")
    batch, _ = display(batch, incoming, fetch)
    return batch["paths"][0]


def grade(path, observations):
    masks, bad, level = measure(path, observations)
    lost = [s for s in bad if metrics(observations[s][0], masks[s][0])["lost"]]
    key = (
        int(not renders(path)),
        len(lost),
        len(bad.intersection(SIZES)),
        len(bad),
        -level - float(likeness(observations[512], masks[512])[0]),
    )
    return {"key": list(key), "lost": sorted(lost), "sizes": sorted(bad)}


def protect(root, batch, observations, move):
    events = {}
    paths = list(batch["paths"])
    if batch["side"] != SIZE or len(paths) != len(observations[512]):
        raise ValueError("missing or unpaired outline data")
    risks = {int(j) for j, e in move["display"].items() if e["kind"] == "unresolved"}
    risks.update(int(j) for j, e in move["lattice"].items() if e == "unresolved")
    for j in sorted(risks):
        obs = {s: x[j : j + 1] for s, x in observations.items()}
        prior = grade(paths[j], obs)
        trial = alternate(root, obs)
        other = grade(trial, obs)
        use = other["key"] < prior["key"]
        if use:
            paths[j] = trial
        events[j] = {"native": prior, "alternate": other, "used": use}
    return {"side": SIZE, "paths": paths}, events


def evaluate(root, part):
    from comparison import read
    from native_fit import recover, seed
    from native_study import LABEL, frozen

    _, teacher, order = load(root, part)
    move = read(root / "native" / part / f"{LABEL}-moves.json")
    key, token = frozen(root)
    if move["ordering"] != order or move["selection"] != token:
        raise ValueError("changed prediction source")
    ids = sorted(
        {int(k) for k, v in move["display"].items() if v["kind"] == "unresolved"}
        | {int(k) for k, v in move["lattice"].items() if v == "unresolved"}
    )
    if not ids:
        return
    obs = acquire(teacher, {s: np.array(ids) for s in PANELS})
    initial = seed(root, obs[512], 1)
    batch, details = recover(root, initial, obs, key)
    repaired, edits = protect(root, batch, obs, details)
    results = {}
    for j, g in enumerate(ids):
        if j not in edits or not renders(repaired["paths"][j]):
            raise ValueError("unrepaired display failure")
        results[teacher.ids[g]] = edits[j]
    print(part, results, flush=True)
    save_json(
        root / "native" / part / "fallback.json",
        {"display": list(LARGE), "events": results},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    a = p.parse_args()
    for k in ("scale_gj", "gj"):
        evaluate(a.root, k)

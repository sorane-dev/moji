"""Single-mask reconstruction with explicit sampling convention and higher UPEM.

No reference measurements except the 512 image are passed to inference. The
smaller structural constraints come from an MJ or Noto image observation model.
"""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from cff_study import estimate
from comparison import read
from dense_fit import BINARY, BLOCK, PILOT, STEPS, calibration, emit, refine
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from fusion_study import request, seed
from large_input import QUERY, SIDE
from large_input_fit import ALL, score, solve
from metrics import save_json
from polish import likeness
from precision import SIZE
from prepare import digest
from quality import compare
from scale_data import teach

DESIGN = {"noto": 1000, "mj": 2048}
GRIDS = {"noto": 16000, "mj": 16384}
VARIANTS = ("direct", "fit", "snap", "fitjoin")
LIMIT = 0.3
ROUNDS = 3


def align_stems(path, domain):
    # Use the source's design lattice for nearly axial segments only. A long
    # line contains independent coverage samples of the same coordinate.
    grid = GRIDS[domain]
    units = DESIGN[domain]
    source = RecordingPen()
    parse_path(path, source)
    vertices = []
    pattern = []
    groups = []
    for op, args in source.value:
        current = len(vertices)
        if op == "moveTo":
            first = current
        elif op == "closePath":
            groups.append([current - 1, first])
        else:
            groups.append(list(range(current - 1, current + len(args))))
        pattern.append((op, len(args)))
        vertices.extend(args)
    f = units / (10 * SIZE)
    a = np.asarray(vertices) * f
    offset = np.array([0, (round(0.88 * grid) - grid) * units / grid])
    a += offset
    out = a.copy()
    for ids in groups:
        spread = np.ptp(a[ids], axis=0)
        if spread.max() < 10:
            continue
        axis = int(np.argmin(spread))
        v = a[ids, axis]
        goal = np.rint(np.median(v))
        if np.max(np.abs(v - goal)) <= LIMIT:
            out[ids, axis] = goal
    pen = SVGPathPen(None)
    data = (out - offset) / f
    cursor = 0
    for op, n in pattern:
        getattr(pen, op)(*[tuple(x) for x in data[cursor : cursor + n]])
        cursor += n
    return pen.getCommands()


def render(batch, domain, sizes=ALL, out=None):
    return emit(batch, sizes, GRIDS[domain], domain == "noto", out)


def select_best(ref, domain, choices):
    paths = []
    best = np.full(len(ref), -np.inf)
    for key, batch in enumerate(choices):
        out, _, clips = render(batch, domain, (SIDE,))
        sim = likeness(ref, out[SIDE])
        for gid in clips[SIDE]:
            sim[gid - 1] = -1.0
        if key == 0:
            paths = list(batch["paths"])
        for j in np.flatnonzero(sim > best):
            paths[j] = batch["paths"][j]
        best = np.maximum(best, sim)
    return {"side": SIZE, "paths": paths}


def bases(incoming, raw, domain, need=VARIANTS):
    ref = {SIDE: raw}
    fine, _ = refine(incoming, ref, GRIDS[domain], domain == "noto", steps=STEPS)
    answers = {"direct": fine, "fit": fine}
    if "snap" in need or "fitjoin" in need:
        snapped = {
            "side": SIZE,
            "paths": [align_stems(p, domain) for p in fine["paths"]],
        }
        answers["snap"] = select_best(raw, domain, (fine, snapped))
        if "fitjoin" in need:
            stages, _ = refine(
                snapped, ref, GRIDS[domain], domain == "noto", steps=ROUNDS
            )
            answers["fitjoin"] = select_best(raw, domain, (fine, snapped, stages))
    return answers


def estimates(root, raw, domain):
    return estimate(root, raw) if domain == "noto" else request(root, raw)[0]


def readout(base, targets, domain, key):
    if key == "direct":
        masks, _, over = render(base, domain)
        return (
            base,
            np.zeros(len(base["paths"]), int),
            score(targets, (SIDE,), masks, over)[0],
        )
    return solve(base, targets, (SIDE,), renderer=lambda x: render(x, domain))


def infer(root, raw, domain, methods, workers, *, initial=None):
    if not methods or not set(methods) <= set(VARIANTS):
        raise ValueError("unknown high-precision method")
    predicted = estimates(root, raw, domain)
    initial = initial or seed(root, raw, workers)
    output = {m: ({"side": SIZE, "paths": []}, [], []) for m in methods}
    for j in range(0, len(raw), BLOCK):
        sl = slice(j, j + BLOCK)
        piece = {"side": SIZE, "paths": initial["paths"][sl]}
        targets = {**{s: predicted[s][sl] for s in QUERY}, SIDE: raw[sl]}
        options = bases(piece, raw[sl], domain, methods)
        for name in methods:
            trial, steps, risks = readout(options[name], targets, domain, name)
            batch, codes, costs = output[name]
            batch["paths"].extend(trial["paths"])
            codes.extend(steps.tolist())
            costs.extend(risks.tolist())
    return output


def assessment(ref, masks, over, names):
    result = compare(ref, masks, over, names)
    missing = sum(v["lost"] for v in result["sizes"].values())
    s = len(names)
    main = result["sizes"]["512"]
    sim = main["iou"]
    grade = (
        (s - result["passed"])
        + missing * 3
        + main["changed"] * 8
        + 1000 * s * (1 - sim)
    )
    return {
        "n": s,
        "pass": result["passed"],
        "lost": missing,
        "native": sim,
        "grade": grade,
        "misses": [result["sizes"][str(k)]["changed"] for k in ALL],
    }


def configuration(root, domain):
    return {
        "domain": domain,
        "compiler": digest(BINARY),
        "design": DESIGN[domain],
        "grid": GRIDS[domain],
        "variants": list(VARIANTS),
        "probe": PILOT,
        "limit": LIMIT,
        "iterations": [STEPS, ROUNDS],
        "inputs": [SIDE],
        "cuts": list(QUERY),
        "model": digest(
            root / ("cff" if domain == "noto" else "fusion") / "selection.json"
        ),
    }


def select(root, domain):
    start = monotonic()
    dest = root / "single" / domain
    dest.mkdir(parents=True, exist_ok=False)
    scores = {k: 0.0 for k in VARIANTS if k != "direct"}
    reports = {}
    for style in ("mincho", "gothic") if domain == "noto" else ("mj",):
        teacher = calibration(root, style)
        raw = teach(teacher, SIDE)
        with gzip.open(root / f"dense/{style}/seed.json.gz", "rt") as f:
            initial = json.load(f)
        proposals = infer(root, raw, domain, VARIANTS, 1, initial=initial)
        reference = {s: teach(teacher, s) for s in (*QUERY, SIDE)}
        results = {}
        for name, (batch, _, _) in proposals.items():
            masks, _, over = render(batch, domain, ALL, dest / f"{style}-{name}.otf")
            summary = assessment(reference, masks, over, teacher.ids)
            results[name] = summary
            if name in scores:
                scores[name] += summary["grade"]
            print(style, name, summary, round(monotonic() - start, 1), flush=True)
        reports[style] = results
    save_json(
        dest / "selection.json",
        {
            "config": configuration(root, domain),
            "scores": scores,
            "results": reports,
            "choice": min(scores, key=scores.get),
            "winner": "kanji1" if domain == "mj" else "cff1",
            "profiles": {"kanji1" if domain == "mj" else "cff1": [SIDE]},
        },
    )
    print(domain, frozen(root, domain), flush=True)


def frozen(root, domain):
    meta = read(root / "single" / domain / "selection.json")
    if meta["config"] != configuration(root, domain) or meta["choice"] != min(
        meta["scores"], key=meta["scores"].get
    ):
        raise ValueError("changed single-mask plan")
    return meta["choice"]


def project(root, raw, domain, workers=2):
    recipe = frozen(root, domain)
    batch, steps, cost = infer(root, raw, domain, [recipe], workers)[recipe]
    return batch, np.asarray(steps), np.asarray(cost)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("domain", choices=DESIGN)
    a = parser.parse_args()
    torch.set_num_threads(1)
    select(a.root, a.domain)

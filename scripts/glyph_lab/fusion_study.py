"""Select additional observations by predicted loss and replay actual CFF output."""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from adaptive import ranking
from adaptive_study import acquire
from comparison import read
from confidence import IMPORTANCE, evaluate, risk_features
from cross_size import GRID
from fusion_net import Fusion, read_plan
from large_input import QUERY, SIDE
from large_input_fit import BLOCK, finish, impose, initial
from large_input_study import GROUPS, verify
from large_input_study import frozen as previous
from metrics import save_json
from outline import compile_otf
from precision import SIZE, model
from prepare import digest
from qa_data import load
from quality import compare
from scale_data import INTERMEDIATE, teach

METHOD = "fusion1"
BUDGETS = (0.10, 0.25, 0.50, 1.0, 1.5)
STRATEGIES = ("expected", "tail", "peak", "combined", "joint", "size")
PARTS = (*GROUPS, "integral_ivs", "integral_gj")


def options(features):
    if not np.isfinite(features).all() or features.shape[1:] != (
        len(QUERY),
        17 + len(QUERY),
    ):
        raise ValueError("invalid uncertainty tensor")
    z = features
    rare = IMPORTANCE * z[:, :, 2]
    mix = 0.45 * z[:, :, 0] + 0.55 * z[:, :, 1]
    return {
        "expected": z[:, :, 1] + rare,
        "tail": z[:, :, 0] + rare,
        "peak": z[:, :, 11] + rare,
        "combined": mix + rare,
        "joint": mix + rare + 0.6 * z[:, :, 9],
        "size": (mix + rare) * np.asarray([1.0, 0.8, 0.5, 0.32]),
    }


def predict(net, raw):
    """Estimate each scale, never consulting the teacher."""
    if raw.dtype != np.uint8 or raw.shape[1:] != (SIDE, SIDE) or not len(raw):
        raise ValueError("single 512 image required")
    tiles = {}
    entire = []
    for s in QUERY:
        blocks = []
        data = []
        for a, gray, spread in net.planes(raw, s):
            blocks.append(impose(gray, a))
            data.append(risk_features(a, spread, s, QUERY))
        tiles[s] = np.concatenate(blocks)
        entire.append(np.concatenate(data))
    return tiles, options(np.stack(entire, 1))


def configuration(root):
    return {
        "prior": previous(root),
        "decisions": {str(s): read_plan(root, s)["winner"] for s in QUERY},
        "signatures": {
            str(s): digest(root / f"fusion/{s}/selection.json") for s in QUERY
        },
        "profiles": {METHOD: [SIDE]},
        "winner": METHOD,
        "budgets": list(BUDGETS),
        "untrained": list(INTERMEDIATE),
        "strategies": list(STRATEGIES),
    }


def calibrate(root):
    folder = root / "fusion"
    cfg = configuration(root)
    rows, teacher, order = load(root, "cal_validation")
    forecasts, candidates = predict(Fusion(root), teach(teacher, SIDE))
    truth = {s: teacher.images(s) for s in QUERY}
    errors = np.stack(
        [evaluate(forecasts[s].astype(float) - 127.5, truth[s]) for s in QUERY], 1
    )
    for i, s in enumerate(QUERY):
        plan = read_plan(root, s)
        obs = plan["validation"][plan["winner"]]
        if errors[:, i].sum(axis=0).tolist() != [obs["changed"], obs["lost"]]:
            raise ValueError("calibration replay drift")
    costs = {}
    table = {}
    for key, score in candidates.items():
        rank = ranking(score)
        stats = []
        cost = 0
        for budget in (0, *BUDGETS):
            remain = rank >= round(len(rows) * budget)
            misses, lost = (
                int(np.any(remain & (errors[:, :, j] > 0), 1).sum()) for j in (0, 1)
            )
            stats.append([len(rows) - misses, lost])
            cost += (1 + 4 * budget**2) * (misses + IMPORTANCE * lost)
        costs[key] = cost
        table[key] = stats
    strategy = min(STRATEGIES, key=costs.get)
    out = folder / "selection.json"
    data = {
        **cfg,
        "strategy": strategy,
        "costs": costs,
        "validation": table,
        "ordering": order,
    }
    if out.exists() and read(out) != data:
        raise ValueError("frozen plan changed")
    save_json(out, data)
    print("validation", cfg["decisions"], strategy, table[strategy], flush=True)


def frozen(root):
    plan = read(root / "fusion/selection.json")
    if any(plan[k] != v for k, v in configuration(root).items()) or plan[
        "strategy"
    ] != min(STRATEGIES, key=plan["costs"].get):
        raise ValueError("wrong fusion configuration")
    return plan["strategy"]


def request(root, raw):
    strategy = frozen(root)
    tiles, score = predict(Fusion(root), raw)
    return tiles, ranking(score[strategy])


def schedule(ranks, count):
    if (
        ranks.ndim != 2
        or ranks.shape[1] != len(QUERY)
        or count < 0
        or count > ranks.size
        or not np.array_equal(np.sort(ranks.ravel()), np.arange(ranks.size))
    ):
        raise ValueError("invalid budget or ranking")
    return {s: np.flatnonzero(ranks[:, j] < count) for j, s in enumerate(QUERY)}


def readings(raw, req, supplied):
    n = len(raw)
    if set(req) != set(QUERY) or set(req) != set(supplied):
        raise ValueError("missing or extra reading")
    rows = [{SIDE: a} for a in raw]
    for s in QUERY:
        ids = req[s]
        values = supplied[s]
        if (
            not np.issubdtype(ids.dtype, np.integer)
            or ids.ndim != 1
            or (ids < 0).any()
            or (ids >= n).any()
            or len(set(ids)) != len(ids)
            or values.dtype != np.uint8
            or values.shape != (len(ids), s, s)
        ):
            raise ValueError("incorrect supplemental image")
        for i, image in zip(ids, values, strict=True):
            rows[i][s] = image
    return rows


def seed(root, raw, workers):
    params = model(root)
    paths = []
    for start in range(0, len(raw), BLOCK):
        paths.extend(initial(raw[start : start + BLOCK], params, workers)["paths"])
    return {"side": SIZE, "paths": paths}


def fit(base, predicted, measured):
    """Group identical observation policies without sharing information."""
    groups = {}
    n = len(measured)
    if len(base["paths"]) != n or base["side"] != SIZE or set(predicted) != set(QUERY):
        raise ValueError("wrong number of glyphs")
    for i, t in enumerate(measured):
        if SIDE not in t or not set(t) <= {*QUERY, SIDE}:
            raise ValueError("missing native image")
        key = tuple(sorted(t))
        groups.setdefault(key, []).append(i)
    result = [None] * n
    moves = np.zeros(n, int)
    cost = np.zeros(n, int)
    for key, ids in groups.items():
        for j in range(0, len(ids), BLOCK):
            block = ids[j : j + BLOCK]
            batch = {"side": SIZE, "paths": [base["paths"][i] for i in block]}
            tiles = {
                s: np.stack([measured[i][s] for i in block])
                if s in key
                else predicted[s][block]
                for s in (*QUERY, SIDE)
            }
            final, steps, risks = finish(batch, tiles, key)
            moves[block] = steps
            cost[block] = risks
            for i, p in zip(block, final["paths"], strict=True):
                result[i] = p
    if not all(result):
        raise ValueError("unfitted outline")
    return {"side": SIZE, "paths": result}, moves, cost


def project(root, raw, workers=2):
    predicted, _ = request(root, raw)
    return fit(seed(root, raw, workers), predicted, [{SIDE: x} for x in raw])


def store(folder, key, batch):
    with gzip.open(folder / f"{key}.json.gz", "wt", compresslevel=1) as f:
        json.dump(batch, f)


def reconsider(base, proposal, predicted, measurements):
    # Only the new observations can trigger a revision. Rejecting an image
    # because of the held-out truth is expressly excluded.
    n = len(measurements)
    if len(base["paths"]) != n or len(proposal["paths"]) != n:
        raise ValueError("incompatible starting outlines")
    views, _, over = compile_otf(
        proposal, QUERY, font_args=["--upem", str(GRID), "--no-simplify"]
    )
    from quality import metrics

    ids = [
        i
        for i, t in enumerate(measurements)
        if any(
            s != SIDE and (i + 1 in over[s] or metrics(a, views[s][i])["changed"])
            for s, a in t.items()
        )
    ]
    paths = list(proposal["paths"])
    if ids:
        block = {"side": SIZE, "paths": [base["paths"][i] for i in ids]}
        observed = [measurements[i] for i in ids]
        subset = {s: predicted[s][ids] for s in QUERY}
        upd, _, _ = fit(block, subset, observed)
        for i, path in zip(ids, upd["paths"], strict=True):
            paths[i] = path
    return {"side": SIZE, "paths": paths}, ids


def audit(root, part, workers, budgets=True):
    start = monotonic()
    rows, teacher, order = load(root, part)
    token = digest(root / "fusion/selection.json")
    dest = root / "fusion" / part
    dest.mkdir(exist_ok=True)
    raw = teach(teacher, SIDE)
    predicted, ranks = request(root, raw)
    print(part, "forecast", len(rows), round(monotonic() - start, 1), flush=True)
    base = seed(root, raw, workers)
    measured = [{SIDE: t} for t in raw]
    single, codes, cost = fit(base, predicted, measured)
    store(dest, METHOD, single)
    plan = {"ordering": order, "selection": token, "rank": ranks.tolist()}
    save_json(dest / "requests.json", plan)
    print(part, "predictions frozen", round(monotonic() - start, 1), flush=True)
    # Images from the full target are confined to scoring. The routine that
    # proposes edits below accepts just the enumerated supplemental images.
    primary = {s: teacher.images(s) for s in QUERY}
    forecast = compare(primary, predicted, {s: [] for s in QUERY}, teacher.ids)
    save_json(dest / "virtual.json", forecast)
    results = {
        METHOD: verify(
            root,
            part,
            METHOD,
            teacher,
            order,
            token,
            single,
            codes.tolist(),
            cost.tolist(),
            primary,
            group="fusion",
            measured_sizes=(SIDE,),
        )
    }
    print(
        part,
        METHOD,
        forecast["passed"],
        results[METHOD],
        round(monotonic() - start, 1),
        flush=True,
    )
    save_json(
        dest / "summary.json",
        {"ordering": order, "selection": token, "results": results},
    )
    if not budgets:
        return
    for frac in (*BUDGETS, None):
        if frac is None:
            key = "fixed24"
            req = {s: np.arange(len(rows) if s == 24 else 0) for s in QUERY}
        else:
            key = f"q{round(frac * 100):03d}"
            req = schedule(ranks, round(len(rows) * frac))
        selected = readings(raw, req, acquire(teacher, req))
        batch, ids = reconsider(base, single, predicted, selected)
        store(dest, key, batch)
        ink, nbytes, out = compile_otf(
            batch, (*QUERY, SIDE), font_args=["--upem", str(GRID), "--no-simplify"]
        )
        entry = compare({**primary, SIDE: raw}, ink, out, teacher.ids)
        failures = [
            r["id"]
            for r, images in zip(entry["rows"], selected, strict=True)
            if any(r[str(s)]["changed"] or r[str(s)]["overflow"] for s in images)
        ]
        entry.update(
            input_failures=failures,
            ordering=order,
            selection=token,
            bytes=nbytes,
            updated=ids,
            request={str(s): a.tolist() for s, a in req.items()},
        )
        save_json(dest / f"{key}.json", entry)
        results[key] = {
            "n": len(rows),
            "five": entry["passed"],
            "updates": len(ids),
            "lost": [x["lost"] for x in entry["sizes"].values()],
            "observed": len(rows) - len(failures),
            "requests": [len(a) for a in req.values()],
        }
        print(part, key, results[key], round(monotonic() - start, 1), flush=True)
        save_json(
            dest / "summary.json",
            {"ordering": order, "selection": token, "results": results},
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=("select", *PARTS))
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--single", action="store_true")
    a = p.parse_args()
    torch.set_num_threads(1)
    if a.part == "select":
        calibrate(a.root)
    else:
        audit(a.root, a.part, a.workers, not a.single)

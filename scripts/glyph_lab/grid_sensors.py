"""Select the grid readout and a sparse request policy on validation glyphs."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from adaptive import BUDGETS, ranking, risk
from comparison import read
from critical import windows
from grid_features import encode
from grid_net import load, predict
from metrics import save_json
from prepare import digest
from qa_data import candidates
from quality import metrics
from scale_data import teach
from scale_net import forecast
from scale_sensors import DIRECT, SMALL, Sensors, evaluate
from scale_study import config
from voting import COHORTS, LEVELS, binarize

SUPPORTED = (*LEVELS, *SMALL, *(s for s in DIRECT if s not in LEVELS))
RULES = ("current", "grid", "average", "regression", "classifier")
POLICIES = ("tiny", "broad", "isolated", "careful")


def priors(root):
    return {
        "base": config(root, "scale1"),
        "readout": digest(root / "grid/readout.npz"),
        "meta": digest(root / "grid/readout.json"),
        "unknown": "grid",
        "policies": list(POLICIES),
        "grids": list(SUPPORTED),
    }


def outputs(sensors, model, raw, s, prior=None):
    x, idx, area = encode(raw, s, sensors.adaptive)
    _, reg, cls = predict(model, x)
    data = {}
    if prior is not None:
        data["current"] = prior
    grid = (reg + cls) * 0.5
    for name, values in (("grid", grid), ("regression", reg), ("classifier", cls)):
        logits = (area - 127.5) / 2.5
        logits[idx] = values
        data[name] = logits.clip(-15, 15)
    if prior is not None:
        data["average"] = (prior + data["grid"]) * 0.5
    return data


def forecasts(sensors, model, raw, sizes, methods, tiles=None, full=False):
    # Outside the calibration grid there is one fixed readout. There is no
    # access to coverage at those sizes, including during model selection.
    need = [
        s
        for s in sizes
        if s in DIRECT and (full or methods[s] in ("current", "average"))
    ]
    priors = sensors.infer(raw, need, tiles)
    for s in sizes:
        if s in SMALL and (full or methods[s] in ("current", "average")):
            priors[s] = forecast(sensors.adaptive, raw, s)
        if not full and methods[s] == "current":
            yield s, priors[s]
            continue
        chunks = []
        for j in range(0, len(raw), 64):
            sl = slice(j, j + 64)
            chunk = outputs(
                sensors, model, raw[sl], s, priors[s][sl] if s in priors else None
            )
            chunks.append(chunk if full else {methods[s]: chunk[methods[s]]})
        joined = {
            key: np.concatenate([item[key] for item in chunks]) for key in chunks[0]
        }
        yield s, joined if full else joined[methods[s]]


def scores(logits):
    base = risk(logits, ["tiny", "broad"])
    # A possible new isolated dot and a predicted one-pixel component both
    # deserve scrutiny. No true connected-component information is used.
    extra = []
    for s in LEVELS:
        level = logits[s]
        idx = np.nonzero(np.abs(level) < 13)
        neighbours = windows(binarize(level), idx)
        alone = (np.delete(neighbours, 4, axis=1) < 128).all(axis=1)
        cost = np.logaddexp(0, -0.55 * np.abs(level[idx])) * alone
        extra.append(np.bincount(idx[0], weights=cost, minlength=len(level)))
    above = np.stack(extra, axis=1)
    base["isolated"] = base["broad"] + 6 * above
    base["careful"] = base["tiny"] + 10 * above
    return base


def calibrate(root):
    start = monotonic()
    base = Sensors(root)
    model = load(root)
    reports = {}
    primary = {}
    target = {}
    for part in COHORTS:
        _, teacher, tiles = candidates(root, part)
        raw = teacher.images(256)
        primary[part] = {}
        target[part] = {}
        reports[part] = {}
        for s, items in forecasts(base, model, raw, SUPPORTED, {}, tiles, full=True):
            truth = teach(teacher, s)
            if set(items) != set(RULES):
                raise ValueError("missing alternative")
            stats = {m: evaluate(items[m], truth) for m in RULES}
            print(
                part,
                s,
                [v["changed"] for v in stats.values()],
                [v["lost"] for v in stats.values()],
                round(monotonic() - start, 1),
                flush=True,
            )
            reports[part][str(s)] = stats
            if s in LEVELS:
                primary[part][s] = items
                target[part][s] = truth

    def grade(s, m):
        rows = [reports[part][str(s)][m] for part in COHORTS]
        return (
            sum(row["changed"] + 4 * row["lost"] for row in rows),
            sum(row["critical_loss"] + 0.1 * row["loss"] for row in rows),
        )

    methods = {s: min(RULES, key=lambda m: grade(s, m)) for s in SUPPORTED}
    costs = {k: 0 for k in POLICIES}
    curves = {}
    for part in COHORTS:
        inputs = {s: primary[part][s][methods[s]] for s in LEVELS}
        measures = [
            [
                metrics(x, y)
                for x, y in zip(target[part][s], binarize(inputs[s]), strict=True)
            ]
            for s in LEVELS
        ]
        error, loss = (
            np.array([[m[k] for m in group] for group in measures], bool).T
            for k in ("changed", "lost")
        )
        curves[part] = {}
        for name, values in scores(inputs).items():
            ranks = ranking(values)
            progress = []
            for budget in BUDGETS:
                missing = ranks >= round(len(ranks) * budget)
                n = int((error & missing).any(axis=1).sum())
                lost = int((loss & missing).any(axis=1).sum())
                costs[name] += n + 8 * lost
                progress.append([n, lost])
            curves[part][name] = progress
    plan = {
        "config": priors(root),
        "methods": {str(k): v for k, v in methods.items()},
        "winner": min(costs, key=costs.get),
        "costs": costs,
        "curves": curves,
        "stats": reports,
    }
    path = root / "grid/sensors.json"
    if path.exists() and read(path) != plan:
        raise ValueError("changed grid selection")
    save_json(path, plan)
    print(methods, plan["winner"], costs, flush=True)


class Grid:
    def __init__(self, root):
        plan = read(root / "grid/sensors.json")
        if plan["config"] != priors(root) or plan["winner"] not in POLICIES:
            raise ValueError("changed image encoder or ranking plan")
        self.base = Sensors(root)
        self.net = load(root)
        self.methods = {int(k): m for k, m in plan["methods"].items()}
        self.policy = plan["winner"]
        if set(self.methods) != set(SUPPORTED) or not set(self.methods.values()) <= set(
            RULES
        ):
            raise ValueError("unsupported coverage policy")

    def infer(self, raw, sizes, tiles=None):
        if any(s != 512 and not 16 <= s <= 224 for s in sizes):
            raise ValueError("out of range grid request")
        active = [s for s in sizes if s != 512]
        methods = {s: self.methods.get(s, "grid") for s in active}
        result = dict(forecasts(self.base, self.net, raw, active, methods, tiles))
        if 512 in sizes:
            result[512] = self.base.infer(raw, (512,))[512]
        return result


def request(root, raw):
    from repair import render_candidates

    paths, side, tiles, _ = render_candidates(root, raw)
    sensors = Grid(root)
    logits = sensors.infer(raw, LEVELS, tiles)
    values = scores(logits)[sensors.policy]
    return ranking(values), values, (raw, logits, paths, side)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    calibrate(p.parse_args().root)

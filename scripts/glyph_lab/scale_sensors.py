"""Choose coverage predictors on validation regions, before testing the vectorizer."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from contours import load_edge
from cross_size import EXTRA
from detail512 import forecast as details
from detail512 import load as load_detail
from metrics import save_json
from prepare import digest
from qa_data import candidates, load
from quality import aggregate, metrics
from scale_data import INTERMEDIATE, reduce_area, teach
from scale_net import forecast as scale_logits
from scale_net import load as load_scale
from subpixel import pixels
from voting import COHORTS, LEVELS, binarize, measure_site, observe

SMALL = (16, 20, 28)
DIRECT = tuple(sorted((*LEVELS, *EXTRA[:-1])))
FORMS = {"detail": (512,), "adaptive": (*DIRECT, *SMALL, *INTERMEDIATE)}


def edge512(raw, params):
    """Subdivide each 8x8 cell predicted by the original network into 2x2."""
    if params["W2"].shape[1] != 64:
        raise ValueError("expected 8x edge model")
    out = []
    for mask in raw:
        idx, patch = pixels(mask, 7)
        v = patch.reshape(len(patch), 49).astype(np.float32) / 255.0 - 0.5
        for j in range(3):
            v = v @ params[f"W{j}"] + params[f"b{j}"]
            if j < 2:
                v = np.maximum(v, 0.0)
        grid = np.tile(mask[:, :, None, None].astype(np.float32), (1, 1, 2, 2))
        grid[idx] = (
            np.clip(v.reshape(len(v), 2, 4, 2, 4) + 0.5, 0, 1).mean(axis=(2, 4)) * 255.0
        )
        out.append(grid.transpose(0, 2, 1, 3).reshape(512, 512))
    return np.stack(out)


def estimate(model, raw, s, votes=None, subset=None):
    """Collect comparable logits. All branches receive the same single raster."""
    if s == 512:
        fine, edges = model
        if subset == "edge":
            return {"edge": ((edge512(raw, edges) - 127.5) / 10).clip(-15, 15)}
        direct = details(fine, raw)
        if subset == "detail":
            return {"detail": direct}
        coarse = ((edge512(raw, edges) - 127.5) / 10).clip(-15, 15)
        return {"detail": direct, "edge": coarse, "average": (coarse + direct) * 0.5}
    if subset == "area":
        return {"area": ((reduce_area(raw, s) - 127.5) / 2).clip(-15, 15)}
    if subset == "vote":
        return {"vote": votes[s]}
    result = scale_logits(model, raw, s)
    choices = {"adaptive": result}
    if subset == "adaptive":
        return choices
    if s in LEVELS:
        choices["vote"] = votes[s]
        choices["average"] = (result + votes[s]) * 0.5
    if subset is None:
        choices["area"] = ((reduce_area(raw, s) - 127.5) / 2).clip(-15, 15)
    return choices


def sources(root, form):
    files = (
        ["edge8-wide.npz", "scale/detail512.json", "scale/detail512.npz"]
        if form == "detail"
        else ["scale/continuous.json", "scale/continuous.npz", "voting/sensors.json"]
    )
    return {name: digest(root / name) for name in files}


def evaluate(prediction, targets):
    prob = measure_site(prediction, targets)
    rows = [metrics(a, b) for a, b in zip(targets, binarize(prediction), strict=True)]
    check = aggregate(rows)
    if check["changed"] != prob["changed"]:
        raise ValueError("inconsistent sensor check")
    return {**prob, "lost": check["lost"]}


def pick(reports):
    order = {}
    for name in reports[0]:
        outcomes = [r[name] for r in reports]
        order[name] = (
            sum(v["changed"] + 3 * v["lost"] for v in outcomes),
            sum(v["critical_loss"] for v in outcomes),
            sum(v["loss"] for v in outcomes),
        )
    return min(order, key=order.get)


def calibrate(root, form):
    model = (
        (load_detail(root), load_edge(root / "edge8-wide.npz")[1])
        if form == "detail"
        else load_scale(root)
    )
    surveys = {}
    for part in COHORTS:
        if form == "detail":
            _, teacher, _ = load(root, part)
            votes = None
            raw = teacher.images(256)
        else:
            _, teacher, tiles = candidates(root, part)
            raw = teacher.images(256)
            votes = observe(root, raw, tiles)
        scores = {}
        for s in FORMS[form]:
            # Process 512px in chunks to bound memory use.
            if s == 512:
                items = []
                for j in range(0, len(raw), 64):
                    block = estimate(model, raw[j : j + 64], s)
                    from fidelity import Master
                    from highres import IPAMJ

                    truth = teach(
                        Master(IPAMJ, [{"id": i} for i in teacher.ids[j : j + 64]]), s
                    )
                    items.append(
                        (len(truth), {k: evaluate(m, truth) for k, m in block.items()})
                    )
                result = {
                    k: {
                        key: sum(
                            (n / len(raw) if key in ("loss", "critical_loss") else 1)
                            * group[k][key]
                            for n, group in items
                        )
                        for key in items[0][1][k]
                    }
                    for k in items[0][1]
                }
            else:
                predicted = estimate(model, raw, s, votes)
                truth = teach(teacher, s)
                result = {k: evaluate(v, truth) for k, v in predicted.items()}
            scores[str(s)] = result
            print(
                part,
                s,
                {k: (v["changed"], v["lost"]) for k, v in result.items()},
                flush=True,
            )
        surveys[part] = scores
    methods = {
        str(s): pick([surveys[p][str(s)] for p in COHORTS])
        for s in FORMS[form]
        if s in DIRECT or s == 512
    }
    output = {"sources": sources(root, form), "methods": methods, "validation": surveys}
    plan = root / f"scale/sensors-{form}.json"
    if plan.exists() and read(plan) != output:
        raise ValueError("inconsistent survey")
    save_json(plan, output)
    print("selected", methods, flush=True)


class Sensors:
    def __init__(self, root):
        self.root = root
        self.methods = {}
        for form in FORMS:
            plan = read(root / f"scale/sensors-{form}.json")
            if plan["sources"] != sources(root, form):
                raise ValueError("changed coverage models")
            self.methods.update({int(s): k for s, k in plan["methods"].items()})
        self.detail = (load_detail(root), load_edge(root / "edge8-wide.npz")[1])
        self.adaptive = load_scale(root)

    def infer(self, raw, sizes, tiles=None):
        use_votes = any(
            s in LEVELS and self.methods[s] in ("average", "vote") for s in sizes
        )
        votes = observe(self.root, raw, tiles) if use_votes else None
        maps = {}
        for s in sizes:
            net = self.detail if s == 512 else self.adaptive
            method = self.methods[s]
            maps[s] = estimate(net, raw, s, votes, method)[method]
        return maps


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("form", choices=FORMS)
    a = p.parse_args()
    calibrate(a.root, a.form)

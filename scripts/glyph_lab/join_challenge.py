"""Blind full-program recovery of an inserted discontinuity.

The classifier must search all admissible pairs of each damaged control, choose
at most one, and restore the original definition without knowing the position
or even the number of the affected strokes. An independent challenge jitters
all stroke coordinates, including those in the negative controls.
"""

import argparse
from itertools import batched
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from join_data import (
    CHUNK,
    DATA,
    LENGTH,
    SCALES,
    pairs,
    parse,
    record,
    replace,
    source,
    split,
    tile,
)
from join_study import BUDGETS, RATE, apply, learn, results
from metrics import save_json
from outline import compile_otf
from prepare import digest
from quality import SIZES, compare
from scale_data import teach

SEED = 781624
CHALLENGES = ("intact", "noisy")


def perturb(program, rng):
    result = []
    for pen in program.split("$"):
        v = pen.split(":")
        if int(v[0]) % 100 in (1, 2, 3, 4, 6, 7) and len(v) in (7, 9, 11):
            offset = rng.uniform(-2.8, 2.8, 2)
            x = np.asarray(v[3:], float).reshape(-1, 2)
            p = np.round(x + offset + rng.uniform(-0.9, 0.9, x.shape), 1)
            if (
                p.min() >= 0
                and p.max() <= 200
                and np.min(np.linalg.norm(np.diff(p, axis=0), axis=1)) >= 0.5
            ):
                v = v[:3] + [f"{q:g}" for q in p.flatten()]
        result.append(":".join(v))
    return "$".join(result)


def nodes(program):
    return [
        a for j, p in enumerate(program.split("$")) if (a := parse(p, j)) is not None
    ]


def prepare(programs, mode):
    rng = np.random.default_rng(SEED)
    clean = []
    broken = []
    answer = []
    for p in programs:
        q = perturb(p, rng) if mode == "noisy" else p
        usable = [x for x in nodes(q) if x.pen.startswith("1:") and x.length >= LENGTH]
        rng.shuffle(usable)
        active = None
        for pen in usable:
            if len(q.split("$")) < 3:
                break
            sample = split(pen, q, rng, True)
            if sample is not None:
                active = sample[0]
                break
        clean.append(q)
        broken.append(q if active is None else active)
        answer.append(active is not None)
    return clean, broken, np.array(answer)


def candidates(lines):
    for i, p in enumerate(lines):
        if len(p.split("$")) > 2:
            for a, b, v in pairs(nodes(p)):
                yield record(i, p, a, b, v, "natural")


def make(root, mode):
    start = monotonic()
    rows, programs, deps, font = source(root, "peer")
    ids = np.flatnonzero([r["partition"] != "cal" for r in rows])
    items = [rows[i] for i in ids]
    clean, broken, answer = prepare([programs[j] for j in ids], mode)
    dest = root / "joins" / f"challenge-{mode}"
    dest.mkdir(exist_ok=False)
    teacher = Master(font, items)
    guide = {s: teach(teacher, s) for s in SCALES}
    docs = []
    with (dest / DATA).open("xb") as f:
        for label, lines in (("control", clean), ("challenge", broken)):
            for group in batched(candidates(lines), CHUNK):
                data, ok = tile(group, deps, guide)
                data.tofile(f)
                docs.extend(
                    {**r, "arm": label, "valid": bool(v)}
                    for (r, _, _), v in zip(group, ok, strict=True)
                )
            print(mode, label, len(docs), round(monotonic() - start, 1), flush=True)
    save_json(
        dest / "data.json",
        {
            "seed": SEED,
            "mode": mode,
            "master": digest(root / "peer/manifest.json"),
            "ids": [v["id"] for v in items],
            "input": digest(dest / DATA),
            "clean": clean,
            "challenge": broken,
            "edited": answer.tolist(),
            "rows": docs,
        },
    )


def select(lines, rows, scores, label):
    picked = np.full(len(lines), -1, int)
    best = np.full(len(lines), -np.inf)
    for j, r in enumerate(rows):
        if r["arm"] != label or not r["valid"]:
            continue
        i = r["master"]
        if scores[j] > best[i]:
            picked[i], best[i] = j, scores[j]
    return best, picked


def restore(lines, rows, selection, cut):
    score, chosen = selection
    output = lines.copy()
    for i in np.flatnonzero(score > cut):
        row = rows[chosen[i]]
        if [lines[i].split("$")[row[k]] for k in ("i", "j")] != row["from"]:
            raise ValueError("changed input")
        output[i] = replace(lines[i], row["i"], row["j"], row["joined"])
    return output


def score(root, mode, method, values, inputs=None):
    dest = root / f"joins/challenge-{mode}"
    info = read(dest / "data.json")
    rows = info["rows"]
    if (
        info["input"] != digest(dest / DATA)
        or info["master"] != digest(root / "peer/manifest.json")
        or info["seed"] != SEED
        or info["mode"] != mode
        or len(rows) != len(values)
    ):
        raise ValueError("changed join challenge")
    clean, broken, edit = info["clean"], info["challenge"], np.asarray(info["edited"])
    controls = select(clean, rows, values, "control")
    chosen = select(broken, rows, values, "challenge")
    _, report = results(root, method)
    calibration = report["results"]["calibration"]["points"]
    stats = {}
    for rate in BUDGETS:
        cut = calibration[str(rate)]["threshold"]
        after = restore(broken, rows, chosen, cut)
        exact = np.asarray([a == b for a, b in zip(clean, after, strict=True)])
        active = chosen[0] > cut
        result = {
            "cut": cut,
            "n": len(clean),
            "edited": int(edit.sum()),
            "false_letters": int((controls[0] > cut).sum()),
            "edited_letters": int((active & edit).sum()),
            "exact": int((exact & edit).sum()),
            "wrong_change": int((~exact & edit & active).sum()),
            "abstained": int((~active & edit).sum()),
        }
        stats[str(rate)] = result
        if rate == RATE:
            print(mode, method, result, flush=True)
            if inputs is not None:
                deps, images, valid = inputs
                current, _, clip = compile_otf(
                    {"glyphs": after, "weight": 400, "dependencies": deps}, SIZES
                )
                out = compare(images, current, clip, info["ids"])
                trial = valid & edit
                result["font"] = {
                    "paired": int(trial.sum()),
                    "pass": int(
                        np.sum(np.array([q["pass"] for q in out["rows"]]) & trial)
                    ),
                }
                for s in SIZES:
                    if not np.array_equal(
                        current[s][trial & exact], images[s][trial & exact]
                    ):
                        raise ValueError(
                            "exact repairs did not reproduce the original raster"
                        )
    np.save(dest / f"{method}.npy", values, allow_pickle=False)
    save_json(
        dest / f"{method}.json",
        {
            "data": digest(dest / "data.json"),
            "scores": digest(dest / f"{method}.npy"),
            "model": digest(root / f"joins/{method}.json"),
            "stats": stats,
        },
    )


def fonts(root, mode):
    dest = root / f"joins/challenge-{mode}"
    info = read(dest / "data.json")
    _, _, deps, _ = source(root, "peer")
    masks = []
    valid = np.asarray(info["edited"], bool)
    for key in ("clean", "challenge"):
        views, _, clips = compile_otf(
            {"glyphs": info[key], "weight": 400, "dependencies": deps}, SIZES
        )
        for v in clips.values():
            valid[np.asarray(v, int) - 1] = False
        masks.append(views)
    matched = compare(*masks, {s: [] for s in SIZES}, info["ids"])
    report = {
        "paired": int(valid.sum()),
        "pass": int(
            sum(1 for i, row in enumerate(matched["rows"]) if valid[i] and row["pass"])
        ),
    }
    print(mode, "damaged", report, flush=True)
    save_json(dest / "baseline.json", report)
    return deps, masks[0], valid


def run(root, mode, kind, trees=None):
    dest = root / f"joins/challenge-{mode}"
    info = read(dest / "data.json")
    rows = info["rows"]
    if kind == "trees":
        raw = np.memmap(dest / DATA, np.uint8, "r", shape=(len(rows), 8, 48, 48))
        proxy, tree = apply(trees, raw, rows)
        score(root, mode, "proxy", proxy)
        score(root, mode, "trees", tree, fonts(root, mode))
    else:
        from join_study import infer

        _, model = results(root, "mean")
        method = model["source"]
        logits = infer(root, "challenge-" + mode, method["epoch"], cases=rows)
        score(root, mode, "paired", logits)
        report = read(dest / "trees.json")
        if report["scores"] != digest(dest / "trees.npy") or report["data"] != digest(
            dest / "data.json"
        ):
            raise ValueError("stale scores")
        merge = (
            logits / method["scale"]["paired"]
            + np.load(dest / "trees.npy") / method["scale"]["trees"]
        )
        score(root, mode, "mean", merge, fonts(root, mode))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=("prepare", "trees", "cnn"))
    a = p.parse_args()
    model = learn(a.root) if a.action == "trees" else None
    for trial in CHALLENGES:
        if a.action == "prepare":
            make(a.root, trial)
        else:
            run(a.root, trial, a.action, model)

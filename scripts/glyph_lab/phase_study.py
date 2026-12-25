"""Evaluate the phase-aware one-image gate against the frozen six-trace baseline."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import FONT_ARGS, issue_counts, load_edge
from gate import coverage, cutoffs, decision, inputs
from metrics import save_json
from outline import compile_otf
from prepare import digest
from qa_data import candidates
from quality import SIZES, compare
from repair import refine, render_candidates

METHODS = {
    "basic": ("original", False),
    "convolution": ("convolution", False),
    "phase": ("phase", False),
    "phase-edge": ("phase", True),
}
COHORTS = ("validation", "supplement")


def config(root):
    sources = inputs(root)
    for s in (24, 48):
        for name in (f"phase{s}", f"phase/critical{s}"):
            for ext in ("npz", "json"):
                key = f"{name}.{ext}"
                sources[key] = digest(root / key)
    for key in (
        "qa/selection.json",
        "repair/selection.json",
        "qa/supplement/manifest.json",
    ):
        sources[key] = digest(root / key)
    return sources


def projectors(root, raw, paths, side, tiles, names, outside=None):
    plan = read(root / "qa/selection.json")
    if (
        inputs(root) != plan["sources"]
        or read(root / "repair/selection.json")["winner"] != "all"
    ):
        raise ValueError("incompatible baseline gate")
    _, params = load_edge(root / "edge8-wide.npz")
    last = None
    for name in names:
        sensor, widen = METHODS[name]
        if last != sensor:
            targets = {}
            choices, risks = decision(
                raw, tiles, root, targets=targets, outside=outside, sensor=sensor
            )
            idx = choices[plan["winner"]]
            last = sensor
        strings, change = refine(
            raw, paths, side, tiles, idx, targets, params, "all", widen=widen
        )
        yield (
            name,
            {"paths": strings, "side": side},
            risks[idx, np.arange(len(raw))],
            change,
        )


def plan_for(root):
    plan = read(root / "phase/selection.json")
    if plan["sources"] != config(root) or plan["settings"] != list(
        METHODS[plan["winner"]]
    ):
        raise ValueError("changed phase correction plan")
    return plan


def project(root, raw):
    plan = plan_for(root)
    paths, side, views, outside = render_candidates(root, raw)
    _, batch, risk, change = next(
        projectors(root, raw, paths, side, views, [plan["winner"]], outside)
    )
    return batch, risk, change


def verify_order(record, rows):
    if [r["id"] for r in rows] != [r["id"] for r in record["rows"]]:
        raise ValueError("incompatible candidate order")


def audit(root, part):
    validation = part in COHORTS
    folder = root / "phase" / part
    folder.mkdir(parents=True, exist_ok=True)
    plan = None if validation else plan_for(root)
    selected = [k for k in METHODS if k != "basic"] if validation else [plan["winner"]]
    rows, master, tiles = candidates(root, part)
    raw = master.images(256)
    base = root / "contours/gj" if part == "gj" else root / "qa" / part
    cache = base / "edge8-wide-r1.json.gz"
    meta = read(root / "qa" / part / "tiles.json")
    if digest(cache) != meta["paths"]:
        raise ValueError("unexpected vector cache")
    with gzip.open(cache, "rt") as stream:
        data = json.load(stream)
    trials = list(
        projectors(root, raw, data["paths"], data["metadata"]["side"], tiles, selected)
    )
    truth = {s: master.images(s) if s != 256 else raw for s in SIZES}
    reports = {"basic": read(root / "repair" / part / "all.json")}
    verify_order(reports["basic"], rows)
    if reports["basic"]["ordering"] != meta["metadata"]["signature"]:
        raise ValueError("different baseline batch")
    for name, batch, risk, change in trials:
        result, nbytes, over = compile_otf(batch, SIZES, font_args=FONT_ARGS)
        record = issue_counts(compare(truth, result, over, master.ids))
        record.update(
            risk=risk.tolist(),
            correction=change.tolist(),
            bytes=nbytes,
            ordering=meta["metadata"]["signature"],
            sources=config(root),
        )
        if name == "basic" and record["rows"] != reports["basic"]["rows"]:
            raise ValueError("baseline changed")
        reports[name] = record
        m = record["sizes"]
        print(
            part,
            name,
            "strict",
            record["passed"],
            "counts",
            record["counts_ok"],
            "changed",
            [v["changed"] for v in m.values()],
            "lost",
            [v["lost"] for v in m.values()],
            "iou",
            round(m["128"]["iou"], 6),
            "edits",
            int(np.count_nonzero(change)),
            "extended",
            int((change < 0).sum()),
            flush=True,
        )
        if not validation:
            ok = np.array([r["pass"] for r in record["rows"]])
            record["coverage"] = coverage(risk, ok, plan["thresholds"])
            for s, values in result.items():
                values.tofile(folder / f"{name}-{s}.raw")
            with gzip.open(
                folder / "selected.json.gz", "wt", compresslevel=1
            ) as stream:
                json.dump(batch, stream)
        save_json(folder / f"{name}.json", record)
    if not validation:
        group = root if part == "gj" else root / "qa"
        for mode in ("previous", "cubic8"):
            reports[mode] = read(group / "fidelity" / part / f"256-{mode}.json")
        controls = ["previous", "cubic8", "basic"]
        summary = assemble(rows, reports, controls, plan["winner"])
        summary["coverage"] = reports[plan["winner"]]["coverage"]
        save_json(folder / "summary.json", summary)
        print(
            part,
            summary["paired"]["basic"]["all"]["strict"],
            summary["coverage"],
            flush=True,
        )


def select(root):
    scores = {}
    data = {}
    src = config(root)
    for name in METHODS:
        data[name] = []
        score = np.zeros(3)
        for part in COHORTS:
            path = (
                root / "repair" / part / "all.json"
                if name == "basic"
                else root / "phase" / part / f"{name}.json"
            )
            report = read(path)
            if name != "basic" and report["sources"] != src:
                raise ValueError("revalidate after training")
            verify_order(report, read(root / "qa" / part / "manifest.json")["rows"])
            data[name].append(report)
            lost = sum(x["lost"] for x in report["sizes"].values())
            score += [
                report["passed"] - lost,
                report["counts_ok"],
                report["sizes"]["128"]["iou"],
            ]
        scores[name] = score.tolist()
    winner = max(scores, key=scores.get)
    # Only the original validation cohort supplies empirical review cutoffs.
    # Report their coverage on the other validation cohort, then on new masks.
    first, second = data[winner]

    def values(item):
        return np.array(item["risk"]), np.array([r["pass"] for r in item["rows"]])

    thresholds = cutoffs(*values(first))
    plan = {
        "winner": winner,
        "settings": list(METHODS[winner]),
        "sources": src,
        "scores": scores,
        "thresholds": thresholds,
        "supplement": coverage(*values(second), thresholds),
    }
    file = root / "phase/selection.json"
    if file.exists() and plan != read(file):
        raise ValueError("phase plan already frozen")
    save_json(file, plan)
    print("selected", winner, scores, thresholds, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=[*COHORTS, "select", "novel", "gj"])
    a = p.parse_args()
    if a.action == "select":
        select(a.root)
    else:
        audit(a.root, a.action)

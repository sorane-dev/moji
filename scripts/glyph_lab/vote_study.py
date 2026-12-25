"""Compare a confidence gate and a full replacement on the same frozen contours."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from comparison import assemble, read
from contours import issue_counts
from gate import coverage, cutoffs
from metrics import save_json
from outline import compile_otf
from phase_study import plan_for, verify_order
from prepare import digest
from qa_data import cache, candidates
from quality import SIZES, compare
from voting import COHORTS, RULES, alternatives, frozen, grid_for, state

EVALUATIONS = ("other_mj", "other_gj", "novel", "gj", "ivs", "scale_gj")


def arrays(record):
    return np.array(record["risk"]), np.array([r["pass"] for r in record["rows"]])


def signature(root):
    return {"sources": state(root), "sensors": digest(root / "voting/sensors.json")}


def select(root):
    meta = signature(root)
    scores = {}
    data = {}
    for rule in RULES:
        records = []
        for part in COHORTS:
            record = read(root / "voting" / part / f"{rule}.json")
            if record["config"] != meta or record["ordering"] != digest(
                root / "qa" / part / "manifest.json"
            ):
                raise ValueError("outdated vote validation")
            verify_order(record, read(root / "qa" / part / "manifest.json")["rows"])
            records.append(record)
        data[rule] = records
        n = sum(x["passed"] for x in records)
        lost = sum(m["lost"] for x in records for m in x["sizes"].values())
        hi = sum(x["sizes"][s]["changed"] for x in records for s in ("128", "256"))
        edits = sum(sum(x["switched"]) for x in records)
        scores[rule] = [
            n - 2 * lost,
            -hi,
            sum(r["sizes"]["128"]["iou"] for r in records),
            -edits,
        ]
    winner = max(scores, key=scores.get)
    challenger = max(RULES[1:], key=scores.get)
    a, b = data[winner]
    thresholds = cutoffs(*arrays(a))
    plan = {
        **meta,
        "winner": winner,
        "grid": grid_for(winner),
        "challenger": challenger,
        "scores": scores,
        "thresholds": thresholds,
        "supplement": coverage(*arrays(b), thresholds),
    }
    file = root / "voting/selection.json"
    if file.exists() and read(file) != plan:
        raise ValueError("already selected the voting model")
    save_json(file, plan)
    print("selected", winner, scores, thresholds, flush=True)


def audit(root, part):
    validation = part in COHORTS
    folder = root / "voting" / part
    folder.mkdir(parents=True, exist_ok=True)
    config = signature(root)
    plan = None if validation else frozen(root)
    selected = RULES if validation else ("baseline", plan["challenger"])
    rows, teacher, tiles = candidates(root, part)
    paths, side, order = cache(root, part)
    if order != digest(
        (root if part == "gj" else root / "qa") / part / "manifest.json"
    ):
        raise ValueError("changed voting cohort")
    raw = teacher.images(256)
    # Complete predictions before accessing ground truth at lower sizes.
    trials = [
        r for r in alternatives(root, raw, paths, side, tiles) if r[0] in selected
    ]
    truth = {s: teacher.images(s) if s != 256 else raw for s in SIZES}
    reports = {}
    for rule, batch, risk, changes, switched in trials:
        grid = grid_for(rule)
        outputs, nbytes, over = compile_otf(
            batch, SIZES, font_args=["--upem", str(grid), "--no-simplify"]
        )
        record = issue_counts(compare(truth, outputs, over, teacher.ids))
        record.update(
            grid=grid,
            risk=risk.tolist(),
            correction=changes.tolist(),
            switched=switched.tolist(),
            bytes=nbytes,
            ordering=order,
            config=config,
        )
        if rule == "baseline" and part in (*COHORTS, "novel", "gj"):
            old = plan_for(root)["winner"]
            ref = root / ("repair" if old == "basic" else "phase") / part
            previous = read(ref / ("all.json" if old == "basic" else f"{old}.json"))
            if record["rows"] != previous["rows"]:
                raise ValueError("the frozen phase control has changed")
        if not validation:
            record["coverage"] = coverage(*arrays(record), plan["thresholds"])
            for s, tile in outputs.items():
                tile.tofile(folder / f"{rule}-{s}.raw")
            if rule == plan["winner"]:
                with gzip.open(
                    folder / "selected.json.gz", "wt", compresslevel=1
                ) as stream:
                    json.dump(batch, stream)
        save_json(folder / f"{rule}.json", record)
        reports[rule] = record
        m = record["sizes"]
        print(
            part,
            rule,
            record["passed"],
            [r["changed"] for r in m.values()],
            [r["lost"] for r in m.values()],
            round(m["128"]["iou"], 6),
            "replaced",
            int(switched.sum()),
            flush=True,
        )
    if not validation:
        # When the incumbent wins, retain a clearly marked unsuccessful challenger.
        chosen = plan["winner"]
        summary = assemble(rows, reports, ["baseline"], chosen)
        if chosen == "baseline":
            summary["exploratory"] = assemble(
                rows, reports, ["baseline"], plan["challenger"]
            )["paired"]
        summary["coverage"] = reports[chosen]["coverage"]
        save_json(folder / "summary.json", summary)
        print(
            part,
            summary["paired"]["baseline"]["all"]["strict"],
            summary["coverage"],
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=[*COHORTS, "select", *EVALUATIONS])
    a = p.parse_args()
    if a.action == "select":
        select(a.root)
    else:
        audit(a.root, a.action)

"""Score the fixed inverse experiments without publishing glyphs, fonts or weights."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import fmean

from replay_inverse import SPLITS, VIEWS, check_split

MODELS = {
    "radical": (
        "synthetic",
        "mixed",
        "mixed-jitter",
        "mixed-queries",
        "mixed-paired",
        "spatial",
        "spatial-real",
        "spatial-long",
        "spatial-render",
        "spatial-joints",
        "spatial-program",
    ),
    "parent": ("spatial", "spatial-program"),
}
COMPARISONS = (
    ("synthetic", "spatial-render"),
    ("spatial-long", "spatial-render"),
    ("spatial-render", "spatial-joints"),
)


def summarize(report, cases, program=False):
    rows = report["rows"]
    expected = {case["id"] for case in cases}
    if len(rows) != len(expected) or {r["id"] for r in rows} != expected:
        raise ValueError("missing, duplicate or unexpected MJ ID")
    for row in rows:
        if not 0 <= row["teacher_iou"] <= 1 or not 0 <= row["input_iou"] <= 1:
            raise ValueError(f"invalid IoU for {row['id']}")
        if type(row["p0"]) is not int or row["p0"] < 0:
            raise ValueError(f"invalid P0 count for {row['id']}")
    p0 = sum(row["p0"] > 0 for row in rows)
    result = {
        "teacher_iou": fmean(row["teacher_iou"] for row in rows),
        "input_iou": fmean(row["input_iou"] for row in rows),
        "p0_rate": p0 / len(rows),
        "stroke_count_accuracy": fmean(
            row["expected_strokes"] == row["predicted_strokes"] for row in rows
        ),
    }
    if any(
        not math.isclose(value, report[key], abs_tol=1e-12)
        for key, value in result.items()
    ):
        raise ValueError("reported averages disagree with individual predictions")
    result = {key: round(value, 6) for key, value in result.items()}
    result["p0_glyphs"] = p0
    result["iou_ge_0_6_without_p0"] = sum(
        row["teacher_iou"] >= 0.6 and row["p0"] == 0 for row in rows
    )
    if program:
        counts = {}
        for key in (
            "expected_affine_refs",
            "in_vocabulary_refs",
            "predicted_refs",
            "matched_refs",
        ):
            counts[key] = sum(row[key] for row in rows)
        counts["incomplete_definitions"] = sum(
            row["incomplete_definition"] for row in rows
        )
        if any(value != report[key] for key, value in counts.items()):
            raise ValueError("inconsistent component counts")
        result.update(counts)
    return result


def paired(cases, left, right):
    """Resample radicals, keeping all glyphs of a radical together."""
    groups = defaultdict(list)
    for case in cases:
        key = case["id"]
        groups[case["radical"]].append(right[key] - left[key])
    groups = list(groups.values())
    rng = Random(133)
    values = sorted(
        fmean(x for g in rng.choices(groups, k=len(groups)) for x in g)
        for _ in range(3000)
    )
    return {
        "mean_difference": round(fmean(x for g in groups for x in g), 6),
        "radical_cluster_interval_95": [round(values[i], 6) for i in (75, 2924)],
    }


def score(root):
    output = {}
    for mode, (directory, digest) in SPLITS.items():
        folder = root / directory
        parts = check_split(folder / "frozen-split.json", mode)
        check_split(folder / "split.json", mode)
        entry = output[mode] = {"split_sha256": digest}
        for partition in ("validation", "test"):
            cases = parts[partition]
            results = {}
            teachers = {}
            predictions = hashlib.sha256()
            for name in MODELS[mode]:
                data = json.loads((folder / f"{name}-{partition}.json").read_text())
                results[name] = {
                    view: summarize(data[view], cases, name == "spatial-program")
                    for view in VIEWS
                }
                # Make the exact predictions comparable without redistributing them.
                for view in VIEWS:
                    for row in sorted(data[view]["rows"], key=lambda r: r["id"]):
                        record = [name, view, row["id"], row["predicted"]]
                        predictions.update(
                            json.dumps(record, separators=(",", ":")).encode()
                        )
                        predictions.update(b"\n")
                teachers[name] = {
                    view: {r["id"]: r["teacher_iou"] for r in data[view]["rows"]}
                    for view in ("ipamj", "noto_serif")
                }
            entry[partition] = {
                "glyphs": len(cases),
                "predictions_sha256": predictions.hexdigest(),
                "radicals": len({case["radical"] for case in cases}),
                "models": results,
            }
            if mode == "radical":
                entry[partition]["differences"] = {
                    f"{b} vs {a}/{view}": paired(
                        cases, teachers[a][view], teachers[b][view]
                    )
                    for a, b in COMPARISONS
                    for view in teachers[a]
                }
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(json.dumps(score(parser.parse_args().output), indent=2, allow_nan=False))

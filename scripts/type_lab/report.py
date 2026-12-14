"""Summarize paired holdout scores. The unit is a glyph, not a pixel."""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import fmean


def compare(item, target, counts):
    m, topo = item["metrics"], item["topology"]

    def difference(key):
        return fmean(abs(a - b) for a, b in zip(m[key], target[key]))

    return {
        "ink": abs(m["ink"] - target["ink"]),
        "center": math.dist(m["center"], target["center"]),
        "span": difference("span"),
        "spread": difference("spread"),
        "gap": difference("gap"),
        "horizontal": item["stem_error"][0],
        "vertical": item["stem_error"][1],
        "entry": item["brush_error"][0],
        "middle": item["brush_error"][1],
        "exit": item["brush_error"][2],
        "topology": float(topo != counts),
        "marks": abs(topo[0] - counts[0]),
        "holes": abs(topo[1] - counts[1]),
        "lost": sum(max(a - b, 0) for a, b in zip(counts, topo)),
        "gray25": item["gray_mae"],
        "iou": item["iou"],
        "shrunk": float(item["fit"] < 1),
    }


def aggregate(rows):
    def avg(values):
        valid = [v for v in values if v is not None]
        return round(fmean(valid), 6) if valid else None

    result = {"n": len(rows)}
    for method in rows[0]:
        result[method] = {k: avg(r[method][k] for r in rows) for k in rows[0][method]}
    for base in ("standard", "probes", "sampled"):
        result[f"wins_{base}"] = {
            k: sum(r["flow"][k] < r[base][k] for r in rows)
            for k in ("ink", "gap", "span", "center", "topology")
        }
    return result


def summarize(path):
    full = []
    groups = defaultdict(list)
    for file in sorted(path.glob("*.jsonl")):
        for line in file.open(encoding="utf8"):
            ch, n, target, counts, candidates = json.loads(line)
            row = {
                method: compare(value, target, counts)
                for method, value in candidates.items()
            }
            groups[file.stem].append(row)
            for method, stats in row.items():
                full.append(
                    {
                        "face": file.stem,
                        "glyph": ch,
                        "unicode": f"U+{ord(ch):04X}",
                        "strokes": n,
                        "method": method,
                        **stats,
                    }
                )
    if not full:
        raise ValueError("no scored glyphs")
    with (path / "scores.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=full[0].keys())
        writer.writeheader()
        writer.writerows(full)
    groups["all"] = [r for rows in list(groups.values()) for r in rows]
    return {name: aggregate(rows) for name, rows in groups.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--summary", type=Path)
    args = p.parse_args()
    result = summarize(args.path)
    (args.summary or args.path / "summary.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(" " * 34, " ".join(f"{k[:6]:6}" for k in result["all"]["flow"]))
    for face, scores in result.items():
        for method in (
            "standard",
            "probes",
            "sampled",
            "unprotected",
            "local",
            "global",
            "mean",
            "heuristic",
            "no_brush",
            "uncalibrated",
            "flow",
        ):
            if method not in scores:
                continue
            values = " ".join(
                "    --" if x is None else f"{x:6.3f}" for x in scores[method].values()
            )
            print(f"{face:25} {method:8} {values}")

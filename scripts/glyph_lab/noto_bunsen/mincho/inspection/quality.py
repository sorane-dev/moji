"""Rank inspection candidates after matching figure numbers.

The cut-offs prioritize visual review. They do not classify a drawing as
correct or incorrect. For cursive kana, report the measurements separately:
a different cursive hand can change the number of intersections throughout.
"""

from __future__ import annotations

import csv
import json
from collections import Counter

import numpy as np
from noto_parts import check, sha

from . import cache, catalog, changes, local, measurements, reviews, scan, sheets
from .structure import EDGE, EM, FIELDS, PAD, SIDE

GLOBAL_REASONS = (
    "線が少ない",
    "線が多い",
    "離れた線",
    "配置の違い",
    "大きな空き",
    "黒みの差",
    "囲みの差",
    "交差数の差",
)


GLOBAL_COUNT = len(GLOBAL_REASONS)
REASONS = GLOBAL_REASONS + tuple(row[1] for row in local.RULES)
FIRST_LOCAL = len(FIELDS) + 2 * 18


def priorities(values):
    """Dimensionless thresholds at a normalized ink size of 112 pixels."""
    m = values.T
    # One-sided intersection deficits, discounted where KAGE has the same
    # deficit against IPAmj. The other channels still check absolute changes.
    a, b, c, d = m[10:18:2]
    ka, kb, kc, kd = m[len(FIELDS) + 10 : len(FIELDS) + 18 : 2]
    near = m[0] + m[5]
    context = m[len(FIELDS)] + m[len(FIELDS) + 5]
    whole = np.stack(
        [
            np.maximum(a - ka, c - kc) * m[1] / 300,
            np.maximum(b - kb, d - kd) * m[6] / 300,
            np.maximum(m[1], m[6]) / 17,
            (near - 0.25 * np.minimum(context, near)) / 3.1,
            np.maximum(m[4], m[9]) / 1440,
            np.abs(np.log(m[23] / m[22])) / 0.265,
            np.maximum(abs(m[18] - m[19]), abs(m[20] - m[21])) / 5,
            (a + b + c + d) / 78,
        ],
        axis=1,
    )

    start = FIRST_LOCAL
    evidence = values[:, start : start + local.LENGTH : local.WIDTH]
    limits = np.asarray([cut for _, _, cut in local.RULES], dtype=np.float32)
    return np.column_stack((whole, evidence / limits))


def frame(row, rule):
    if rule < GLOBAL_COUNT:
        return row[24:28]
    offset = FIRST_LOCAL + local.WIDTH * (rule - GLOBAL_COUNT)
    return row[offset + 1 : offset + 5]


def areas(row, rule=0):
    """Screen region in thousandths of an em for the three aligned columns."""
    x, y, w, h = frame(row, rule)
    if not w or not h:
        return []
    boxes = []
    for left, top, width, height in row[-12:].reshape(3, 4):
        boxes.append(
            [
                round(
                    float(1000 * (left + (x - EDGE) * width / SIDE - PAD - EM / 2) / EM)
                ),
                round(
                    float(1000 * (top + (y - EDGE) * height / SIDE - PAD - EM / 2) / EM)
                ),
                round(float(1000 * w * width / SIDE / EM)),
                round(float(1000 * h * height / SIDE / EM)),
            ]
        )
    return boxes


def category(label):
    if label.startswith("GJ"):
        return "GJ"
    return "kana" if label.startswith("MJ09") else "MJ"


def report(
    specs, mat, output, digest, edits=None, delta=None, recent=None, measured=None
):
    check(np.isfinite(mat).all() and len(mat) == len(specs), "Invalid screen results")
    parts = priorities(mat)
    severity = parts.max(axis=1)
    metrics = Counter()
    counts = Counter()
    queued = Counter()
    high = Counter()
    ranks = {}
    base = parts[:, :GLOBAL_COUNT].max(axis=1)
    extra = parts[:, GLOBAL_COUNT:].max(axis=1)
    for section in ("MJ", "GJ", "kana"):
        rows = [i for i, s in enumerate(specs) if category(s[0]) == section]
        for rank, i in enumerate(sorted(rows, key=lambda i: -severity[i]), 1):
            ranks[i] = rank
    entries = {}
    with (output / "structure.tsv").open("w", encoding="utf8", newline="") as stream:
        tsv = csv.writer(stream, delimiter="\t", lineterminator="\n")
        tsv.writerow(
            [
                "figure",
                "class",
                "ref_gid",
                "KAGE_gid",
                "OFL_gid",
                "priority",
                "class_rank",
                "review",
                "reasons",
                *FIELDS,
                "overall_priority",
                "local_priority",
                "main_reason",
                "focus_x",
                "focus_y",
                "focus_w",
                "focus_h",
                *(row[0] for row in local.RULES),
                "sequence",
            ]
        )
        for i, ((label, code, original, ka, ofl), measure) in enumerate(
            zip(specs, mat, strict=True)
        ):
            section = category(label)
            counts[section] += 1
            score = round(float(severity[i]), 5)
            chosen = severity[i] >= 1 and section != "kana"
            reason = [
                int(j) for j in np.argsort(-parts[i], kind="stable") if parts[i, j] >= 1
            ]
            focus = int(parts[i].argmax())
            level = "separate" if section == "kana" else ""
            if chosen:
                level = "review"
                queued[section] += 1
                if severity[i] >= 1.5:
                    level = "first"
                    high[section] += 1
                metrics.update(reason)
                entries[label] = [
                    ranks[i],
                    score,
                    reason,
                    areas(measure, focus),
                    [int(v) for v in measure[10:18:2]],
                ]
            tsv.writerow(
                [
                    label,
                    section,
                    original,
                    ka,
                    ofl,
                    score,
                    ranks[i],
                    level,
                    " / ".join(REASONS[j] for j in reason),
                    *[f"{v:g}" for v in measure[: len(FIELDS)]],
                    round(float(base[i]), 5),
                    round(float(extra[i]), 5),
                    REASONS[focus] if chosen else "",
                    *[int(x) for x in frame(measure, focus)],
                    *[f"{v:g}" for v in measure[FIRST_LOCAL : -12 : local.WIDTH]],
                    " ".join(f"U+{cp:04X}" for cp in code),
                ]
            )
    check(
        counts == {"MJ": 58843, "kana": 286, "GJ": 9420},
        "Incomplete administrative screen",
    )
    data = {
        "proof": digest,
        "files": {"report": "structure.tsv", "history": "reviews.tsv"},
        "edits": edits or {},
        "counts": dict(counts),
        "high": dict(high),
        "review": dict(queued),
        "reasons": REASONS,
        "local_start": GLOBAL_COUNT,
        "detectors": [metrics[j] for j in range(len(REASONS))],
        "items": entries,
    }
    if measured is not None:
        data["files"]["parts"] = "parts.tsv"
        data["parts"] = measured
    if delta is not None:
        data["files"]["changes"] = "changes.tsv"
        data["changes"] = delta
    if recent is not None:
        data["files"]["round"] = "round.tsv"
        data["round"] = recent
    catalog.emit(output / "quality.js", "MinchoQuality", data)
    print(
        "Structural screen",
        dict(counts),
        "review",
        dict(queued),
        "first",
        dict(high),
        flush=True,
    )
    return data


def create(
    faces,
    inventory,
    output,
    jobs,
    folder=None,
    baseline=None,
    previous=None,
    *,
    previous_art=False,
):
    specs = scan.specimens(faces, inventory)
    mat = cache.apply(faces, specs, jobs, folder, scan.run)
    edits, delta, checks, keys = reviews.attach(faces, specs, output, baseline)
    measured = measurements.measure(faces, specs, checks, keys, output, folder)
    recent = (
        changes.audit(previous, faces, specs, edits, output, review_round=True)
        if previous
        else None
    )
    if previous_art and recent and recent["figures"]:
        recent["sheets"] = sheets.previous(
            previous, faces, specs, recent["figures"], output, recent["baseline"]
        )
    data = report(specs, mat, output, faces["om"][2], edits, delta, recent, measured)
    info = {
        "proof": data["proof"],
        "profile": cache.profile(),
        "input_sha256": {
            key: value[2]
            for key, value in faces.items()
            if key in ("ipa", "ac", "km", "kg", "om", "og")
        },
        "inventory": sha(inventory),
        "em": EM,
        "side": SIDE,
        "padding": EDGE,
        "counts": data["counts"],
        "review": data["review"],
        "first": data["high"],
        "parts": measured["summary"],
        "history": dict(Counter(e[0] or "sample" for e in edits.values())),
        "tests": dict(zip(data["reasons"], data["detectors"], strict=True)),
        "local_thresholds": {k: limit for k, _, limit in local.RULES},
        "output_sha256": {
            name: sha(output / name)
            for name in ("quality.js", "structure.tsv", "reviews.tsv", "parts.tsv")
        },
    }
    if delta:
        info["changes"] = delta
        info["output_sha256"]["changes.tsv"] = sha(output / "changes.tsv")
        print("Prior release", delta, flush=True)
    if recent is not None:
        info["round"] = {
            k: v for k, v in recent.items() if k not in ("sheets", "figures")
        }
        info["round"]["figures"] = len(recent["figures"])
        info["output_sha256"]["round.tsv"] = sha(output / "round.tsv")
        print("Prior review", info["round"], flush=True)
    (output / "screen-info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf8",
    )
    return data

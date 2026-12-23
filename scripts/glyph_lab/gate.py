"""Select contours and estimate review risk from a single 256px input.

The learned selector sees the same six candidate fonts as the previous one.
Only validation chooses the decision function and empirical risk thresholds.
"""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from comparison import assemble
from contours import combine, issue_counts
from critical import estimate_risk, load, phase_estimate
from metrics import save_json
from prepare import digest
from projection import penalties
from qa_data import candidates
from quality import SIZES, compare
from raster_proxy import area, estimate

OPTIONS = ("baseline", "prioritize256", "learned", "combined", "risk", "conservative")
PRECISIONS = (0.99, 0.97, 0.95)


def decision(raw, tiles, root, *, targets=None, outside=None, sensor="original"):
    if sensor not in ("original", "phase", "convolution"):
        raise ValueError("invalid small-size predictor")
    n = len(raw)
    legacy = np.zeros((len(tiles[256]), n), np.float32)
    soft = np.zeros_like(legacy)
    predicted = np.zeros_like(legacy)
    high = np.zeros_like(legacy)
    if outside is not None:
        if outside.shape != high.shape:
            raise ValueError("expected one extent flag per glyph and variant")
        high[outside] += 32
    for s in (256, 128):
        reference = area(raw, s)
        if targets is not None:
            targets[s] = reference
        high += penalties(reference, tiles[s])
    for s in (24, 48):
        proxy = estimate(raw, s, root / f"proxy{s}.npz")
        classifier = (
            None if sensor == "convolution" else load(root, s, sensor == "phase")
        )
        conv = phase_estimate(root, raw, s) if sensor != "original" else None
        if targets is not None:
            targets[s] = np.empty_like(proxy)
        for j in range(0, n, 128):
            block = slice(j, j + 128)
            subset = [a[block] for a in tiles[s]]
            best, uncertainty = estimate_risk(
                raw[block],
                subset,
                proxy[block],
                classifier,
                conv[block] if conv is not None else None,
            )
            if targets is not None:
                targets[s][block] = best
            mean = np.mean(subset, axis=0, dtype=np.float32)
            prior = np.rint(0.75 * mean + 0.25 * proxy[block]).astype(np.uint8)
            legacy[:, block] += penalties(prior, subset)
            predicted[:, block] += penalties(best, subset)
            soft[:, block] += uncertainty
    scores = {
        "baseline": legacy + high,
        "prioritize256": legacy + 4 * high,
        "learned": predicted + high,
        "combined": predicted + legacy + 3 * high + 0.2 * soft,
        "risk": soft + 3 * high,
        "conservative": soft + 1.5 * predicted + 3 * high,
    }
    return {
        k: np.argmin(v, axis=0) for k, v in scores.items()
    }, soft + 2 * high + 0.25 * predicted + 0.10 * legacy


def select_tiles(tiles, idx):
    out = {}
    for s in SIZES:
        chosen = np.empty_like(tiles[s][0], subok=False)
        for i, group in enumerate(tiles[s]):
            keep = idx == i
            chosen[keep] = group[keep]
        out[s] = chosen
    return out


def cutoffs(risk, ok):
    order = np.argsort(risk, kind="stable")
    sorted_risk = risk[order]
    total = np.arange(1, len(ok) + 1)
    success = ok[order].cumsum() / total
    end = np.r_[sorted_risk[1:] != sorted_risk[:-1], True]
    thresholds = {}
    for target in PRECISIONS:
        possible = np.flatnonzero((success >= target) & (total >= 32) & end)
        thresholds[str(target)] = (
            float(sorted_risk[possible[-1]]) if len(possible) else -1.0
        )
    return thresholds


def coverage(risk, ok, thresholds):
    reports = {}
    for target, t in thresholds.items():
        keep = risk <= t
        reports[target] = {
            "n": int(keep.sum()),
            "passed": int((keep & ok).sum()),
            "precision": float(ok[keep].mean()) if keep.any() else None,
            "fraction": float(keep.mean()),
        }
    return reports


def inputs(root):
    sources = [root / "qa" / f"critical{s}.npz" for s in (24, 48)]
    sources += [root / f"proxy{s}.npz" for s in (24, 48)]
    sources += [
        root / "edge8-wide.npz",
        root / "qa/train/manifest.json",
        root / "qa/validation/manifest.json",
    ]
    return {str(p.relative_to(root)): digest(p) for p in sources}


def verify_font(root, part, idx, expected):
    folder = root / "qa" / part
    cache = (
        root / "contours" / "gj" if part == "gj" else folder
    ) / "edge8-wide-r1.json.gz"
    if digest(cache) != json.loads((folder / "tiles.json").read_text())["paths"]:
        raise ValueError("cached paths changed")
    with gzip.open(cache, "rt") as f:
        data = json.load(f)
    output, nbytes, outside = combine(data["paths"], idx, data["metadata"]["side"])
    if any(outside.values()) or any(
        not np.array_equal(output[s], expected[s]) for s in SIZES
    ):
        raise ValueError("recompiled font differs from candidate renderings")
    return nbytes


def audit(root, part):
    out = root / "qa" / part
    plan = root / "qa/selection.json"
    if part != "validation":
        selected = json.loads(plan.read_text())
        if inputs(root) != selected["sources"]:
            raise ValueError("changed quality gate")
    rows, m, tiles = candidates(root, part)
    raw = m.images(256)
    choices, risk = decision(raw, tiles, root)
    print(part, "decisions", len(rows), flush=True)
    # Freeze all choices before reading the other reference sizes.
    truth = {s: raw if s == 256 else m.images(s) for s in SIZES}
    names = (
        OPTIONS
        if part == "validation"
        else tuple(dict.fromkeys(["baseline", selected["winner"]]))
    )
    results = {}
    scores = {}
    for name in names:
        output = select_tiles(tiles, choices[name])
        report = issue_counts(compare(truth, output, {s: [] for s in SIZES}, m.ids))
        nbytes = (
            None
            if part == "validation"
            else verify_font(root, part, choices[name], output)
        )
        report.update(choices=choices[name].tolist(), bytes=nbytes)
        report["risk"] = risk[choices[name], np.arange(len(rows))].tolist()
        results[name] = report
        lost = sum(a["lost"] for a in report["sizes"].values())
        scores[name] = [
            report["passed"] - lost,
            report["counts_ok"],
            report["sizes"]["128"]["iou"],
        ]
        print(
            part,
            name,
            report["passed"],
            report["counts_ok"],
            lost,
            round(scores[name][-1], 6),
            flush=True,
        )
        save_json(out / f"{name}.json", report)
    if part == "validation":
        winner = max(scores, key=scores.get)
        record = results[winner]
        ok = np.array([r["pass"] for r in record["rows"]])
        thresholds = cutoffs(np.array(record["risk"]), ok)
        selected = {
            "winner": winner,
            "sources": inputs(root),
            "scores": scores,
            "thresholds": thresholds,
        }
        save_json(plan, selected)
    record = results[selected["winner"]]
    ok = np.array([r["pass"] for r in record["rows"]])
    limits = coverage(np.array(record["risk"]), ok, selected["thresholds"])
    summary = assemble(rows, results, ["baseline"], selected["winner"])
    summary.update(thresholds=selected["thresholds"], coverage=limits)
    save_json(out / "summary.json", summary)
    print(part, selected["winner"], limits, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=["validation", "test", "gj"])
    a = p.parse_args()
    audit(a.root, a.part)

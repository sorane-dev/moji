"""Paired MJ-IVS diagnostics using the default shape only as a distractor."""

import argparse
from pathlib import Path

import numpy as np
from comparison import read
from fidelity import Master
from gallery import tiles
from highres import IPAMJ
from identity import retention
from metrics import iou, save_json
from qa_data import load
from quality import SIZES


def ratio(a, b):
    return a / b if b else None


def summarize(records):
    differences = [r for r in records if r["margin"] is not None]
    prefs = [r["margin"] for r in differences]
    positive = sum(r["variant_ink"] for r in differences)
    negative = sum(r["different"] - r["variant_ink"] for r in differences)
    retained = sum(r["retained"] for r in differences)
    ink = sum(r["retained_ink"] for r in differences)
    return {
        "n": len(records),
        "distinguishable": len(differences),
        "variant_closer": sum(v > 0 for v in prefs),
        "tied": sum(v == 0 for v in prefs),
        "default_closer": sum(v < 0 for v in prefs),
        "margin": float(np.mean(prefs)) if prefs else None,
        "margin_p05": float(np.quantile(prefs, 0.05)) if prefs else None,
        "ink_retention": ratio(ink, positive),
        "gap_retention": ratio(retained - ink, negative),
        "sign_retention": ratio(retained, positive + negative),
        "sign_sites": positive + negative,
        "all_sites_correct": sum(
            r["different"] > 0 and r["different"] == r["retained"] for r in differences
        ),
        "distinct_signs": sum(r["different"] > 0 for r in differences),
    }


def audit(root, label, part="ivs"):
    rows, teacher, ordering = load(root, part)
    defaults = Master(IPAMJ, [{"id": x["default"]} for x in rows])
    path = root / label / part
    method = read(path.parent / "selection.json")["winner"]
    output = {"selection": method, "variants": {}}
    for name in dict.fromkeys(
        ("baseline", method) if label == "voting" else ("initial", method)
    ):
        info = read(path / f"{name}.json")
        if info["ordering"] != ordering or teacher.ids != [
            r["id"] for r in info["rows"]
        ]:
            raise ValueError("changed variation order")
        predicted = tiles(path, name, len(rows))
        results = []
        groups = {}
        for s in SIZES:
            ref = teacher.images(s)
            alt = defaults.images(s)
            scored = []
            for j, (a, b, c) in enumerate(zip(ref, alt, predicted[s], strict=True)):
                proper = iou(a, c)
                if abs(info["rows"][j][str(s)]["iou"] - proper) > 1.0e-9:
                    raise ValueError("reconstructed image does not match its record")
                entry = {
                    "id": rows[j]["id"],
                    "default": rows[j]["default"],
                    "glyph": proper,
                    "base": iou(b, c),
                    "pair": iou(a, b),
                    **retention(a, b, c),
                }
                scored.append(entry)
            groups[str(s)] = {
                "all": summarize(scored),
                "close": summarize([r for r in scored if r["pair"] >= 0.9]),
                "very_close": summarize([r for r in scored if r["pair"] >= 0.95]),
            }
            results.append(scored)
            stats = groups[str(s)]["all"]
            print(
                label,
                name,
                s,
                stats["variant_closer"],
                stats["distinguishable"],
                round(stats["margin"], 5),
                round(stats["sign_retention"], 5),
                flush=True,
            )
        output["variants"][name] = groups
        save_json(
            path / f"{name}-retention.json",
            {
                "rows": [
                    {str(s): r for s, r in zip(SIZES, values, strict=True)}
                    for values in zip(*results, strict=True)
                ]
            },
        )
    save_json(path / "distinctions.json", output)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("labels", nargs="+")
    ap.add_argument("--part", choices=["ivs", "fresh_ivs"], default="ivs")
    args = ap.parse_args()
    for label in args.labels:
        audit(args.root, label, args.part)

"""Paired audit of an affine proposal and a copy with internal spacing.

All queries and proposals must match exactly. The GJ reference influences
the fit and selection, so these are draft-screening counts and not test
accuracy. No images, edited catalog entries, or KAGE programs are copied.
"""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from sources import hash_of

from . import HOME


def need(condition):
    if not condition:
        raise ValueError("reports are not comparable or stale")


def inspect(affine, spacing, output):
    records = {}
    for label, path in [("rect", affine), ("copy", spacing)]:
        report = json.loads(path.read_bytes())
        need(report.get("format") == 2 and report["review_only"] is True)
        records[label] = report
    first, second = records.values()
    for k in (
        "reference",
        "component_proposals",
        "dump",
        "catalog",
        "fit_count",
        "print_count",
        "mincho",
        "gothic",
    ):
        need(first.get(k) == second.get(k))
    totals = {}
    cases = []
    for label, report in records.items():
        totals[label] = {"byDraft": Counter(), "byFigure": Counter(), "veto": Counter()}
    for x, y in zip(first["rows"], second["rows"], strict=True):
        for k in ("figure", "cp", "name", "original", "expanded", "baseline", "tried"):
            need(x[k] == y[k])
        case = {"figure": x["figure"], "results": []}
        layers = {}
        for z in (x, y):
            sample = z["composition"]
            options = sample["alternatives"]
            layers[z is y] = options
        for a, b in zip(layers[False], layers[True], strict=True):
            need(a["fit"] == b["fit"] and a["tile"] == b["tile"] and "spacing" not in a)
            case["results"].append({})
        for key, alts in zip(totals, (layers[False], layers[True]), strict=True):
            seen = set()
            for rec, alt in zip(case["results"], alts, strict=True):
                p = alt["proof"]
                prev = x["baseline"]["iou"]
                after = alt["score"]["iou"]
                policy = alt["passes_existing_rule"]
                better = after > prev
                clean = not p["regressions"]
                improved = bool(p["improvements"])
                flags = {
                    "all": True,
                    "better": better,
                    "policy": policy,
                    "printClean": clean,
                    "improved": improved,
                    "policyImproved": policy and improved,
                    "policyClean": policy and clean,
                    "betterClean": better and clean,
                    "eligible": policy and clean and improved,
                }
                if key == "copy":
                    flags["fitted"] = "spacing" in alt
                totals[key]["veto"].update({t.split("/")[-1] for t in p["regressions"]})
                for k, v in flags.items():
                    if v:
                        totals[key]["byDraft"][k] += 1
                        seen.add(k)
                    else:
                        totals[key]["byDraft"][k] += 0
                        totals[key]["byFigure"][k] += 0
                rec[key] = [round(prev, 6), round(after, 6), policy, improved, clean]
            totals[key]["byFigure"].update(seen)
        cases.append(case)
    needed = {
        r["figure"]
        for r in cases
        if any(t["copy"][2] or t["copy"][4] for t in r["results"])
    }
    review = {r["figure"]: r for r in second["rows"] if r["figure"] in needed}
    out = {
        "format": 1,
        "reviewOnly": True,
        "reports": [hash_of(affine), hash_of(spacing)],
        "source": first["reference"],
        "proposals": first["component_proposals"],
        "totalInitial": first["summary"]["tried"],
        "totals": totals,
        "shortlist": [x for x in cases if x["figure"] in needed],
        "columns": [
            "iouBefore",
            "iouAfter",
            "passesExistingRule",
            "anyPrintImprovement",
            "noPrintVeto",
        ],
    }
    output.write_text(json.dumps(out, indent=1) + "\n")
    (spacing.parent / "local.json").write_text(json.dumps(review))
    print(totals, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--affine", type=Path, default=HOME / "all/review.json")
    p.add_argument("--spacing", type=Path, default=HOME / "spacing-all/review.json")
    p.add_argument("--out", type=Path, default=HOME / "ablation.json")
    a = p.parse_args()
    inspect(a.affine, a.spacing, a.out)

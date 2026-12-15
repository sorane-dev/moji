"""Choose the controlled draft on validation only; retain the controls.

Selection uses three equally weighted proportions with a single washout
check (the real-ink reference and the reading-only reference are observed
on these same validation rows). Not a scale of aesthetic quality.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from sources import ROOT, hash_of
from linked_ink import CHOICES
from jibo_data import read


def rank(record):
    assert record["split"] == "val"
    rows = record["records"]["4"]["results"]

    def get(method, field, treatment="specified"):
        return rows[treatment + "-" + method][field]["mean"]

    ranking = {}
    for method, spec in CHOICES.items():
        if spec.paint != "spelled":
            continue
        terms = dict(
            reading=get(method, "reading"),
            full=get(method, "full"),
            pair=get(method, "two_ok", "changed"),
        )
        gray = max(get(method, "haze"), get(method, "haze", "changed"))
        fit = sum(terms.values()) / 3
        ranking[method] = dict(**terms, haze=gray, score=fit, allow=gray <= 0.035)
    use = max([m for m, r in ranking.items() if r["allow"]], key=lambda m: ranking[m]["score"])
    return dict(method=use, validation=ranking)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, default=ROOT / "linked-compare")
    a = p.parse_args()
    src = a.base / "summary.json"
    results = rank(read(src)) | dict(source=hash_of(src))
    for k, v in results["validation"].items():
        print(k, *(round(t, 5) for t in v.values()))
    print("selected", results["method"])
    (a.base / "selected.json").write_text(json.dumps(results, indent=1) + "\n")

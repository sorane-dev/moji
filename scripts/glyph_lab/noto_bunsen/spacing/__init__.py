"""Study Sans 0.008. A second pass on crowded strokes, weight and small sizes."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from noto_parts import check

from .. import contacts

ROOT = Path(__file__).parent
VERSION = "0.008"
FONT_SHA = "39eba66639713ea28b13ba2579a01f3f4a6dfe2848ae9f196b87506b687d8935"
LEDGER_SHA = "840f0d2649b0f186a3213d48ce148ea1e3fd2b4f1376e3fd867a5ae444793121"
CURVES_SHA = "1eb621d93b5e276a839e285d942101083240a93d95a777fdd94d6609dfffaed7"


def recipes():
    edits = contacts.read_drawings(
        ROOT / "spacing.tsv",
        ROOT / "spacing.json",
        LEDGER_SHA,
        CURVES_SHA,
        total=113,
        priority=20,
    )
    previous = contacts.recipes()
    for label, entry in edits.items():
        if label in previous:
            check(
                not entry["priority"]
                and entry["group"] in ("weight", "smalltype", "fine")
                and entry["drawing"] != previous[label]["drawing"]
                and all(
                    entry[k] == previous[label][k] for k in ("cp", "regions", "probes")
                ),
                f"Invalid revision or changed inspection criteria for {label}",
            )
        else:
            check(
                entry["group"] == ("dense" if entry["priority"] else "crowded"),
                f"Unexpected priority for {label}",
            )
    check(
        Counter(e["group"] for e in edits.values())
        == {"dense": 20, "crowded": 35, "smalltype": 5, "weight": 37, "fine": 16},
        "Unexpected review groups",
    )
    return edits

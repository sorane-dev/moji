"""Inspect ONE KAGE proposal or write a separate, unapproved preview.

No native engine, font, reference, GPU or Python wheels required. Refuse stale
input, metadata changes, multi-stroke diffs and endpoint/style-code swaps.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

CATALOG = Path("crates/moji-kage-editor/public/gj-catalog.json")
PLAN = Path("presets/ink-lab/kage-review.json")
FORMAT = "inklab-kage-review-1"
ROUTING = PLAN.with_name("kage-routing.json")
PIN = "dbb601cd843e9dcc08800463b0e840be700bcc55"
GRIDS = [[128, 0.0], [256, 0.0], [512, 0.0], [512, 0.5], [384, 0.25], [768, 0.0], [1024, 0.75]]
TYPES = {1: 2, 2: 3, 3: 3, 4: 3, 6: 4, 7: 4}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def exactly(seq):
    found = list(seq)
    require(len(found) == 1, "expected exactly one matching item")
    return found[0]


def amend(raw, data):
    require(digest(raw) == data["sha256"], "definition changed since review")
    strokes = raw.split("$")
    slot = data["entry"]
    require(type(slot) is int and 0 <= slot < len(strokes), "stroke number")
    require(strokes[slot] == data["from"], "source entry mismatch")
    a = strokes[slot].split(":")
    b = data["to"].split(":")
    count = TYPES.get(int(a[0]) % 100)
    require(
        count is not None and len(a) == len(b) == 3 + 2 * count and a[:3] == b[:3],
        "only endpoints of drawn strokes can change",
    )
    end = data["point"]
    require(type(end) is int and end in (0, count - 1), "only first or last point")
    j = 3 + 2 * end
    require(a[:j] == b[:j] and a[j + 2 :] == b[j + 2 :], "extra changes")
    x, y = map(float, a[j : j + 2])
    u, v = map(float, b[j : j + 2])
    shift = [round(u - x, 3), round(v - y, 3)]
    require(shift == data["shift"] and 0 < math.hypot(u - x, v - y) <= 1.50001, "shift")
    require(0 <= u <= 200 and 0 <= v <= 200, "outside the em")
    other = 5 if end == 0 else j - 2
    h, k = map(float, a[other : other + 2])
    require((x != h or u == h) and (y != k or v == k), "changed an axial tangent")
    require(math.hypot(u - h, v - k) >= 3, "short tangent")
    pts = []
    for line in strokes:
        parts = line.split(":")
        n = TYPES.get(int(parts[0]) % 100)
        if n and len(parts) == 3 + 2 * n:
            pts.extend((float(parts[t]), float(parts[t + 1])) for t in range(3, len(parts), 2))
    require(pts.count((x, y)) == 1, "shared point")
    strokes[slot] = data["to"]
    text = "$".join(strokes)
    require(digest(text) == data["resultSha256"], "edited hash")
    return text


def preview(plan, source, gj):
    require(
        plan["format"] == FORMAT and plan["engine"] == PIN and plan["status"] == "unapproved",
        "unknown plan",
    )
    require(hashlib.sha256(source).hexdigest() == plan["catalog"], "catalog revision mismatch")
    row = exactly(r for r in json.loads(source)["items"] if r["figure_name"] == gj)
    require(
        row["reviewer_status"] in ("ai_draft", "high_confidence", "needs_review", "abstain"),
        "not a generated draft",
    )
    item = exactly(i for i in plan["items"] if i["gj"] == gj)
    require(
        item["name"] == row["glyphwiki_name"] and item["warningsAdded"] == 0 and item["evidence"],
        "not verified",
    )
    return dict(
        kind="inklab-unapproved-preview",
        engine=plan["engine"],
        gj=gj,
        name=row["glyphwiki_name"],
        evidence=item["evidence"],
        nativeAcceptsPair=item["accept"],
        change=item["edit"],
        before=row["kage"],
        after=amend(row["kage"], item["edit"]),
    )


def routed(plan_bytes, routing, source, gj):
    """Fail closed. Raster results never override the engine's native veto."""
    require(
        routing["pin"] == PIN and hashlib.sha256(plan_bytes).hexdigest() == routing["reviewSha"],
        "review packet does not match the engine checks",
    )
    plan = json.loads(plan_bytes)
    decision = routing["decision"]
    require(
        decision["profile"] == "balanced" and decision["grids"] == GRIDS,
        "different rendering conditions",
    )
    gate = exactly(r for r in decision["drafts"] if r["gj"] == gj)
    require(
        gate["action"] == "reproducible"
        and not gate["warnings"]
        and gate["sites"] == [[2, 2, 0] for _ in GRIDS],
        "edit unnecessary, variable or harmful after rendering",
    )
    test = preview(plan, source, gj)
    require(
        gate["strict"] is True and test["nativeAcceptsPair"] is True,
        "blocked by native pair comparison",
    )
    require(exactly(test["evidence"])["profile"] == gate["profile"], "different profile")
    return dict(
        **test,
        status="unapproved",
        model=decision["profile"],
        sites=gate["sites"],
        grids=GRIDS,
        catalogSha256=plan["catalog"],
        reviewSha256=routing["reviewSha"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gj", required=True)
    src = p.add_mutually_exclusive_group()
    src.add_argument("--catalog", type=Path, default=CATALOG)
    src.add_argument(
        "--pinned", action="store_true", help="read exactly the tested git object via git show"
    )
    p.add_argument("--routing", type=Path, default=ROUTING)
    p.add_argument("--plan", type=Path, default=PLAN)
    p.add_argument("--out", type=Path, help="new preview JSON only, never overwrite")
    o = p.parse_args()
    try:
        source = (
            subprocess.check_output(["git", "show", f"{PIN}:{CATALOG.as_posix()}"])
            if o.pinned
            else o.catalog.read_bytes()
        )
        rev = routed(o.plan.read_bytes(), json.loads(o.routing.read_text()), source, o.gj)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OSError,
        subprocess.CalledProcessError,
    ) as e:
        p.error(str(e))
    text = json.dumps(rev, ensure_ascii=False, indent=2)
    if o.out:
        with o.out.open("x") as f:
            f.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()

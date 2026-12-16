"""Build a local queue for reversible KAGE endpoint suggestions.

Generate only single-entry edits. No style codes, component references,
other contours, or shared points are rewritten. Distances are in 0..200
KAGE units. The compiler and a separate stability test run afterwards.
"""

from argparse import ArgumentParser
from collections import Counter
from math import hypot
from hashlib import sha256
from pathlib import Path
import json

from .probe import LAB, CATALOG, DEFAULT
from .signals import ROOT, lines, single, MODES, PROFILES


def entries(kage):
    for index, line in enumerate(kage.split("$")):
        parts = line.split(":")
        t = int(parts[0]) % 100
        numbers = {1: 2, 2: 3, 3: 3, 4: 3, 6: 4, 7: 4}
        if t not in numbers or len(parts) != 3 + 2 * numbers[t]:
            continue
        values = list(map(float, parts[3:]))
        pts = list(zip(values[::2], values[1::2], strict=True))
        yield index, parts, pts


def active(row, diag):
    """First test the changes since the last catalog. Don't edit old records."""
    for label in PROFILES[:3]:
        for mode in MODES[:-1]:
            q = diag["current"].get(label, {}).get(mode, [])
            if not q:
                continue
            past = diag.get("was", {}).get(label, {}).get(mode, [])
            yield label, mode, q, bool(row["was"] and mode == "review" and len(q) > len(past))


def group(row, info):
    if any(r[-1] for r in info):
        return "weight-change"
    if not any(label == "regular" and mode == "review" for label, mode, _, _ in info):
        if any(label == "regular" and mode in ("ttf", "cff") for label, mode, _, _ in info):
            return "export-only"
        return "stress-only"
    return "regular"


def distance(x, y, rect):
    a, b, c, d = [v * (200 / 128) for v in rect]
    # Prefer the boundary of a counter over the center of its empty region.
    dx = max(a - x, x - c, 0)
    dy = max(b - y, y - d, 0)
    if max(dx, dy):
        return hypot(dx, dy)
    return min(x - a, c - x, y - b, d - y)


def options(kage, boxes, max_points=10):
    axes = list(entries(kage))
    count = Counter(pt for _, _, pts in axes for pt in pts)
    moves = []
    for index, parts, pts in axes:
        for end in (0, len(pts) - 1):
            x, y = pts[end]
            if count[x, y] > 1:
                continue
            gap = min(distance(x, y, r) for r in boxes)
            if gap > 20:
                continue
            a, b = pts[-2] if end else pts[1]
            if hypot(x - a, y - b) < 4:
                continue
            moves.append((gap, index, end, parts, pts))
    for _, index, end, parts, pts in sorted(moves)[:max_points]:
        x, y = pts[end]
        a, b = pts[-2] if end else pts[1]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            # Preserve straight axes and horizontal/vertical tangents exactly.
            if (x == a and dx) or (y == b and dy):
                continue
            for d in (0.5, 1.0) if dx * dy else (0.5, 1.0, 1.5):
                u, v = round(x + dx * d, 1), round(y + dy * d, 1)
                if not (0 <= u <= 200 and 0 <= v <= 200 and hypot(u - a, v - b) >= 3):
                    continue
                if not 0 < hypot(u - x, v - y) <= 1.50001:
                    continue

                def fmt(q):
                    return f"{q:.1f}".removesuffix(".0")

                tail = parts.copy()
                tail[3 + 2 * end : 5 + 2 * end] = [fmt(u), fmt(v)]
                yield {
                    "entry": index,
                    "point": end,
                    "after": ":".join(tail),
                    "shift": [round(u - x, 3), round(v - y, 3)],
                }


def replace(kage, edit):
    parts = kage.split("$")
    index = edit["entry"]
    item = parts[index].split(":")
    updated = edit["after"].split(":")
    assert len(item) == len(updated) and item[:3] == updated[:3] and int(item[0]) % 100 != 99
    assert edit["point"] in (0, (len(item) - 5) // 2)
    j = 3 + 2 * edit["point"]
    assert item[:j] == updated[:j] and item[j + 2 :] == updated[j + 2 :]
    shift = [round(float(updated[n]) - float(item[n]), 3) for n in (j, j + 1)]
    assert shift == edit["shift"] and 0 < hypot(*shift) <= 1.50001
    parts[index] = edit["after"]
    return "$".join(parts)


def run(o):
    catalog = single(o.repo / CATALOG)
    keyed = {r["figure_name"]: r for r in catalog["items"]}
    output = []
    counts = Counter()
    for row, diag in zip(lines(ROOT / "audit.jsonl"), lines(ROOT / "regions.jsonl"), strict=True):
        gj = row["gj"]
        assert diag["gj"] == gj
        source = keyed[gj]
        assert source["glyphwiki_name"] == row["name"]
        if source["reviewer_status"] not in (
            "ai_draft",
            "high_confidence",
            "needs_review",
            "abstain",
        ):
            continue
        info = list(active(row, diag))
        if not info:
            continue
        cohort = group(row, info)
        counts[cohort] += 1
        if o.gj and gj not in o.gj:
            continue
        if o.groups and cohort not in o.groups:
            continue
        if cohort == "weight-change":
            focus = [a for a in info if a[-1]]
        elif cohort in ("regular", "export-only"):
            focus = [a for a in info if a[0] == "regular"]
        else:
            focus = info
        rects = {tuple(q["rect"]) for _, _, regions, _ in focus for q in regions}
        kage = source["kage"]
        edits = list(options(kage, rects, o.points))
        for e in edits:
            replace(kage, e)
        output.append(
            dict(
                gj=gj,
                group=cohort,
                cp=row["cp"],
                name=row["name"],
                before=sha256(kage.encode()).hexdigest(),
                edits=edits,
            )
        )
    print(counts, "selected", len(output), "edits", sum(len(r["edits"]) for r in output))
    dest = LAB / "proposals" / o.run
    dest.mkdir(exist_ok=True, parents=True)
    (dest / "input.json").write_text(json.dumps(output, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--gj", nargs="+")
    p.add_argument("--points", type=int, default=10)
    p.add_argument(
        "--groups", nargs="+", choices=["weight-change", "regular", "export-only", "stress-only"]
    )
    run(p.parse_args())

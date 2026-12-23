"""Verify compiled variable glyphs against the full CFF1 and the release plan.

The native helper uses FreeType, reads the selected faces and writes only
compact diagnostics. No comparison is inferred from the Python solver.
Each slice is restartable and content addressed, including the checker.
"""

import argparse
import csv
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

import numpy as np
from fontTools.ttLib import TTFont
from pan_font import prefix
from pan_plan import GROUPS, SIZES, digest, read, store

PART = 1536
NAMED = (300, 400, 500, 600, 700)


def files(root, style, group):
    path = root / "pan" / style / "fonts"
    return [path / (prefix(style, group) + suffix + ".otf") for suffix in ("", "-VF")]


def blank(root, group):
    if group == "GJ":
        return {1}
    if group == "EX":
        return set()
    return {
        q["gid"]
        for q in read(root / f"pan/plan-{group}.json")["rows"]
        if q["source"] == "space" or (q["source"] == "mj" and not q["audit"])
    }


def rows(file):
    with file.open() as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def series(row, name):
    return [float(row[name + str(w)]) for w in NAMED]


def defects(row, empty=False, notdef=False):
    if int(row["bad"]):
        yield "winding"
    if bool(int(row["points"])) == empty:
        yield "unexpected_blank"
    if empty:
        return
    if int(row["hits"]):
        yield "intersection"
    if notdef:
        return
    a = series(row, "a")
    if any(y <= x for x, y in zip(a, a[1:])):
        yield "frozen"
    if min(series(row, "m")) < 1:
        yield "invisible128"
    if min(series(row, "s")) < 1:
        yield "invisible24"


def summary(entries, space):
    issues = {}
    flags = Counter()
    cosmetic = {}
    seen = set()
    normal = 0
    ratios = []
    for row in entries:
        gid = int(row["gid"])
        if gid in seen:
            raise ValueError("duplicate glyph")
        seen.add(gid)
        bad = list(defects(row, gid in space, not gid))
        if bad:
            flags.update(bad)
            issues[str(gid)] = dict(
                flags=bad, weight=int(row["hit_at"] or 0), hits=int(row["hits"]), bad_at=int(row["bad_at"])
            )
        if gid == 0 or gid in space:
            continue
        normal += 1
        a = series(row, "a")
        if a[1]:
            ratios.append([x / a[1] for x in a])
        notes = []
        if int(row["count_changes"]):
            notes.append("point_coalescence")
        if float(row["drop"]) > 0:
            notes.append("reversal")
        if float(row["drop"]) > 0.001:
            notes.append("over_0.1pct")
        if a[4] < a[1] * 1.1:
            notes.append("bold_under_10pct")
        for key, size in (("s", 24), ("m", 128)):
            level = series(row, key)
            if any(b <= x for x, b in zip(level, level[1:])):
                notes.append(f"coverage{size}")
        if notes:
            cosmetic[str(gid)] = notes
            flags.update(notes)
    return dict(
        visible=normal,
        count=len(seen),
        flags=dict(flags),
        errors=issues,
        review=cosmetic,
        percentiles=np.quantile(ratios, [0.0, 0.01, 0.5, 0.99, 1.0], axis=0).tolist(),
    )


def scan(root, style, group, workers, stride, geometry, label):
    reg, vf = files(root, style, group)
    for file in (reg, vf):
        meta = read(file.with_suffix(".json"))
        if (
            meta["sha"] != digest(file)
            or meta["style"] != style
            or meta["group"] != group
            or meta["sample"]
            or meta["plan"] != digest(root / f"pan/plan-{group}.json")
        ):
            raise ValueError("changed or partial edition")
    return scan_files(
        reg, vf, root / "pan/pan_verify", root / "pan" / style / group / label, style, group,
        SIZES[GROUPS.index(group)], blank(root, group), workers, stride, geometry,
    )


def scan_files(reg, vf, verifier, base, style, group, count, spaces, workers, stride=1, geometry=1):
    """Check an independent Regular / VF pair with a caller-supplied slot plan."""
    t = monotonic()
    if stride <= 0 or 100 % stride or geometry < 0:
        raise ValueError("invalid inspection interval")
    with TTFont(vf, lazy=True) as f:
        if f["maxp"].numGlyphs != count:
            raise ValueError("inconsistent glyph count")
        if [(q.axisTag, q.minValue, q.defaultValue, q.maxValue) for q in f["fvar"].axes] != [
            ("wght", 300, 400, 700)
        ]:
            raise ValueError("missing axis")
        if [q.coordinates["wght"] for q in f["fvar"].instances] != list(NAMED):
            raise ValueError("missing instance")
    config = dict(
        source=digest(reg),
        font=digest(vf),
        tool=digest(verifier),
        count=count,
        style=style,
        group=group,
        step=stride,
        geometry=geometry,
    )
    base.mkdir(exist_ok=True, parents=True)
    if (base / "config.json").exists() and read(base / "config.json") != config:
        raise ValueError("verification directory refers to a different edition")
    store(base / "config.json", config)

    def test(i):
        j = min(i + PART, count)
        path = base / f"{i:05}.tsv"
        if not path.exists():
            tmp = path.with_suffix(".tmp")
            subprocess.run(
                [verifier, reg, vf, tmp, str(i), str(j), str(stride), str(geometry)],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            tmp.replace(path)
        data = list(rows(path))
        if [int(r["gid"]) for r in data] != list(range(i, j)):
            raise ValueError("truncated audit")
        print(
            "verified",
            style,
            group,
            i,
            j,
            "crossings",
            sum(bool(int(r["hits"])) for r in data),
            round(monotonic() - t, 1),
            flush=True,
        )
        return path

    with ThreadPoolExecutor(max_workers=workers) as pool:
        slices = list(pool.map(test, range(0, count, PART)))
    result = summary((x for p in slices for x in rows(p)), spaces)
    result.update(
        config=config,
        slices={p.name: digest(p) for p in slices},
        positions=(400 // stride + 1) * result["visible"],
    )
    if result["count"] != count:
        raise ValueError("unverified glyphs")
    store(base / "report.json", result)
    print(
        "complete",
        style,
        group,
        result["visible"],
        result["positions"],
        result["flags"],
        "to fix",
        len(result["errors"]),
        round(monotonic() - t, 1),
        flush=True,
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style")
    p.add_argument("group", choices=GROUPS)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--stride", type=int, default=1)
    p.add_argument("--geometry", type=int, default=1)
    p.add_argument("--label", default="integer")
    scan(**vars(p.parse_args()))

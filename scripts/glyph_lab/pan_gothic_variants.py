"""Restore both members of each collapsed Gothic MJ variant pair.

Do not let a high matching score against two duplicate source drawings
override character identity. The replacement and source audit are bound
to the original release and both plans with SHA-256.
"""

import argparse
from pathlib import Path

import freetype as ft
import numpy as np
from pan_fix import validate
from pan_guard import defects
from pan_plan import digest, read, sources, store
from pan_shapes import WIDTH, chunk_read, chunk_write, make
from pan_targets import targets


def prepare(root):
    font = root / "pan/Gothic/fonts/BunsenGothicStudy-MJ.otf"
    path = font.with_suffix(".variants.json")
    report = read(path)
    if report["font"] != digest(font) or report["reference"] != digest(sources(root)["Gothic"]):
        raise ValueError("stale variant check")
    needed = sorted({v[k] for v in report["collapsed"] for k in ("i", "j")})
    if not set(needed).issubset(targets(root, "MJ")) or not needed:
        raise ValueError("unexpected candidates")
    old = ft.Face(str(sources(root)["Gothic"]), index=0)
    folder = root / "pan/Gothic/MJ/variant-camera"
    folder.mkdir(exist_ok=True, parents=True)
    stamp = dict(
        prior=report["font"],
        audit=digest(path),
        reference=report["reference"],
        plan=digest(root / "pan/plan-MJ.json"),
        reverted=needed,
    )
    plan = read(root / "pan/plan-MJ.json")["rows"]
    data = [dict(plan[k], source="release", ref=k) for k in needed]
    for i in range(0, len(data), WIDTH):
        rows = make(data[i : i + WIDTH], {"release": old}, "Gothic", "MJ")
        for v in rows:
            if v["kind"] != "bitmap":
                raise ValueError("unable to restore glyph")
            v["kind"] = "kage"
        chunk_write(folder / f"{i:05}.json.gz", stamp, rows)
    store(folder / "audit.json", report)
    store(folder / "plan.json", stamp)
    print("restored", len(needed), flush=True)


def check(root):
    folder = root / "pan/Gothic/MJ"
    stamp = read(folder / "variant-camera/plan.json")
    index = folder / "distinct/index.json"
    data = read(index)
    if (
        data["config"]["plan"] != stamp["plan"]
        or data["summary"]["failed"]
        or digest(folder / "variant-camera/audit.json") != stamp["audit"]
    ):
        raise ValueError("unsound edits")
    entries = []
    for name, sha in data["files"].items():
        path = folder / "distinct" / name
        if digest(path) != sha:
            raise ValueError("different overlay")
        entries.extend(chunk_read(path)["rows"])
    if sorted(r["gid"] for r in entries) != stamp["reverted"]:
        raise ValueError("missing variant")
    tested = validate(root, [(v, np.asarray(v["moves"])) for v in entries])
    issues = {
        r["gid"]: list(defects(item))
        for r, item in zip(entries, tested, strict=True)
        if list(defects(item))
    }
    if issues:
        raise ValueError(str(issues))
    store(
        folder / "distinct/verified.json",
        dict(
            source=digest(index),
            plan=digest(folder / "variant-camera/plan.json"),
            reverted=stamp["reverted"],
            checked=len(entries) * 401,
        ),
    )
    print(len(entries), "restored and checked at all integer weights", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["prepare", "check"])
    a = p.parse_args()
    {"prepare": prepare, "check": check}[a.action](a.root)

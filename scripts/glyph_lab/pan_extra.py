"""Optional unambiguous supplementary observations in the EX face.

Each source in this experiment must map exclusively to the intended glyph.
Keep all other regular contours from the existing edition. This also supplies
a bounded, sparse editing pass for style transfer experiments.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import cv2
import freetype as ft
import numpy as np
from pan_axis import solve
from pan_plan import digest, read, sources, store
from pan_predict import infer
from pan_repair import adjust
from pan_shapes import WIDTH, chunk_read, chunk_write, make
from pan_teacher import faces, variable
from pan_trace import compare


def write_edit(folder, rows, meta):
    blocks = {}
    for row in rows:
        blocks.setdefault(row["gid"] // WIDTH * WIDTH, []).append(row)
    stamps = {}
    for i, items in blocks.items():
        dest = folder / f"{i:05}.json.gz"
        chunk_write(dest, meta, items)
        stamps[dest.name] = digest(dest)
    return stamps


def observe(root):
    pan = root / "pan"
    src = variable(root, "Mincho")
    matches = pan / "serif-targets.json"
    selection = read(matches)
    targets = selection["EX"]
    if digest(src) != selection["info"]["source"]:
        raise ValueError("changed source")
    folder = pan / "Mincho/EX/serif-camera"
    folder.mkdir(exist_ok=True, parents=True)
    config = dict(targets=digest(matches), source=digest(src), weight=400)
    camera = faces(src, "Mincho")[400]
    t = monotonic()
    total = Counter()
    for start in range(0, len(targets), WIDTH):
        entries = [dict(q, source="serif") for q in targets[start : start + WIDTH]]
        file = folder / f"{start:05}.json.gz"
        if file.exists():
            doc = chunk_read(file)
            if doc["config"] != config:
                raise ValueError("unexpected capture")
            data = doc["rows"]
        else:
            data = make(entries, {"serif": camera}, "Mincho", "EX")
            for row in data:
                if row["kind"] == "bitmap":
                    row["kind"] = "serif"
            chunk_write(file, config, data)
        total.update(r["kind"] for r in data)
        print("serif", start, dict(total), round(monotonic() - t, 1), flush=True)
    if total["retry"]:
        raise ValueError("unresolved captures")


def edit(root, checkpoint, style, group, inputs, output):
    cv2.setNumThreads(1)
    pan = root / "pan"
    directory = pan / style / group
    folder = directory / output
    folder.mkdir(exist_ok=True, parents=True)
    files = sorted((directory / inputs).glob("*.json.gz"))
    edited = []
    failed = []
    meta = dict(
        plan=digest(pan / f"plan-{group}.json"),
        style=style,
        group=group,
        inputs={p.name: digest(p) for p in files},
        model=digest(checkpoint),
    )
    if (style, group) == ("Gothic", "GJ"):
        selection = directory / inputs / "selection.json"
        if not selection.exists():
            raise ValueError("missing GJ choice audit")
        meta.update(transfer=True, selection=digest(selection))
    report = []
    start = monotonic()
    for file in files:
        rows = chunk_read(file)["rows"]
        predictions = infer(rows, checkpoint)
        for row in rows:
            from pan_axis import calibrated

            y = calibrated(predictions[row["gid"]], style)
            moves, info = solve(row, y)
            if moves is None:
                moves, info = adjust(row, y)
            if moves is None:
                failed.append(row["gid"])
                continue
            report.append(info)
            edited.append(dict(row, moves=moves.tolist()))
        print("axis", file.name, len(edited), len(failed), round(monotonic() - start, 1), flush=True)
    if not edited or len(set(x["gid"] for x in edited)) != len(edited):
        raise ValueError("empty or duplicate edits")
    stamps = write_edit(folder, edited, meta)
    summary = dict(accepted=len(edited), failed=failed)
    store(folder / "index.json", dict(config=meta, files=stamps, summary=summary, report=report))
    print("complete", group, summary, flush=True)


def audit(root, name):
    directory = root / "pan/Mincho"
    path = directory / "fonts" / name
    src = variable(root, "Mincho")
    f = ft.Face(str(path))
    ref = faces(src, "Mincho")[400]
    release = ft.Face(str(sources(root)["Mincho"]), index=2)
    data = read(root / "pan/serif-targets.json")["EX"]
    report = {}
    for size in (24, 128, 256):
        x = np.array(
            [
                [
                    *compare(ref, q["ref"], release, q["gid"], size),
                    *compare(ref, q["ref"], f, q["gid"], size),
                ]
                for q in data
            ]
        )
        report[size] = dict(
            count=len(x),
            hard_before=float(x[:, 0].mean()),
            hard=float(x[:, 2].mean()),
            soft_before=float(x[:, 1].mean()),
            soft=float(x[:, 3].mean()),
            lower=int((x[:, 3] < x[:, 1]).sum()),
            worst=float(x[:, 3].min()),
        )
        print(size, report[size], flush=True)
    store(path.with_suffix(".serif.json"), dict(font=digest(path), target=digest(src), summary=report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    cmds = parser.add_subparsers(dest="step", required=True)
    cmds.add_parser("camera")
    axes = cmds.add_parser("motion")
    axes.add_argument("checkpoint", type=Path)
    axes.add_argument("--style", default="Mincho")
    axes.add_argument("--group", default="EX")
    axes.add_argument("--inputs", default="serif-camera")
    axes.add_argument("--output", default="serif")
    measure = cmds.add_parser("measure")
    measure.add_argument("name")
    args = vars(parser.parse_args())
    {"camera": observe, "motion": edit, "measure": audit}[args.pop("step")](**args)

"""Exercise the two-phase image CLI with exactly the requested observations."""

import argparse
import csv
import shutil
import tempfile
from pathlib import Path

import freetype as ft
import numpy as np
import torch
from comparison import read
from metrics import save_json
from outline import set_origin
from PIL import Image
from prepare import digest, render
from qa_data import load
from quality import metrics
from replay_specimen import REGRESSION, programs
from specimen import build
from voting import LEVELS
from panels_data import LEVELS as PANELS

PROFILES = {
    "ask-panels":(512,PANELS),"ask-cost":(512,PANELS),
    "cells": (256, LEVELS),
    "confidence": (256, LEVELS),
    **{m: (512, (*LEVELS, 256)) for m in ("ask512", "ask-peer", "ask-guard","ask-bridge","ask-print","ask-clean","ask-edge")},
}


def request_file(path, names, levels, count,*,pixels=None):
    with path.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    keys = [(r["glyph"], int(r["size"])) for r in rows]
    allocated=set(keys)
    if pixels is not None:
        total=sum(s*s for _,s in keys)
        if (total>pixels or any(total+s*s<=pixels and (k,s) not in allocated
                                  for k in names for s in levels)):
            raise ValueError("misallocated pixel budget")
        count=len(keys)
    if (
        [int(r["request"]) for r in rows] != list(range(1, count + 1))
        or len(allocated) != count
        or any(a not in names or s not in levels for a, s in keys)
        or not np.isfinite([float(r["uncertainty"]) for r in rows]).all()
    ):
        raise ValueError("invalid observation plan")
    return keys


def single(out, runtime, mode, teacher, glyphs, count, *, keep=None):
    base, levels = PROFILES[mode]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        d = Path(tmp)

        def supply(name, s):
            folder = d / name
            folder.mkdir(exist_ok=True)
            set_origin(teacher.face, s)
            x = render(teacher.face, teacher.gids[glyphs[name]], s)
            Image.fromarray(255 - x).save(folder / f"{s}.png")

        for name in glyphs:
            supply(name, base)
        files = [d / n for n in glyphs]
        plan = d / "plan"
        build(runtime, mode, files, plan, requests=count, plan_only=True)
        if [p.name for p in plan.iterdir()] != ["requests.csv"]:
            raise ValueError("planning should only request observations")
        asked = request_file(plan / "requests.csv", glyphs, levels, count,
            pixels=count if mode=="ask-cost" else None)
        if keep is not None:
            print("acquiring", len(asked), "requested images", flush=True)
            shutil.copytree(plan, keep / "plan")
        for name, s in asked:
            supply(name, s)
        target = d / "result"
        build(runtime, mode, files, target, requests=count)
        if keep is not None:
            shutil.copytree(target, keep / "result")
        if digest(target / "requests.csv") != digest(plan / "requests.csv"):
            raise ValueError("changed ranking after receiving new images")
        font = target / "local-preview.otf"
        cff = programs(font, range(len(files)))
        face = ft.Face(str(font))
        report = read(target / "manifest.json")
        if (
            digest(font) != report["sha256"]
            or report["mode"] != mode
            or len(report["rows"]) != len(files)
        ):
            raise ValueError("invalid export")
        entry = {}
        comparisons = 0
        by_name={name:[base] for name in glyphs}
        for name,s in asked:
            by_name[name].append(s)
        for j, (name, i) in enumerate(glyphs.items()):
            row = report["rows"][j]
            planes = by_name[name]
            hashes = {str(s): digest(d / name / f"{s}.png") for s in planes}
            if (
                row["file"] != name
                or row["sha256"] != hashes
                or set(row["fit"]) != set(hashes)
            ):
                raise ValueError("wrong set of acquired images")
            missed = []
            for s in planes:
                for f in (teacher.face, face):
                    set_origin(f, s)
                source = render(teacher.face, teacher.gids[i], s)
                clipped = []
                actual = render(face, face.get_char_index(0xF0000 + j), s, clipped)
                q = metrics(source, actual)
                if any(q[k] != row["fit"][str(s)][k] for k in q):
                    raise ValueError("wrong replayed measurement")
                if q["changed"] or clipped:
                    missed.append(s)
                comparisons += 1
            if row["unresolved_sizes"] != sorted(missed) or not cff[j]:
                raise ValueError("wrong unresolved report")
            entry[name] = cff[j]
        return asked, entry, comparisons, report["unresolved_glyphs"]


def verify(root, runtime, out, mode):
    _, teacher, _ = load(root, "gj")
    challenge=REGRESSION
    if mode in ("ask-bridge","ask-print","ask-clean","ask-edge"):
        challenge=tuple(dict.fromkeys([*REGRESSION,"gj006815","gj000671","gj001743","gj008575"]))
    if mode in ("ask-print","ask-clean","ask-edge"):
        challenge=tuple(dict.fromkeys([*challenge,"gj002291","gj007094"]))
    group = {k: teacher.ids.index(k) for k in challenge}
    # Add one exact tie with a different name to exercise the stable order.
    group["zz-repeat"] = group[REGRESSION[0]]
    n = len(group)
    values = []
    limit = n * len(PROFILES[mode][1])
    counts=(0,n//2,n,limit)
    if mode=="ask-cost":
        counts=(0,2016*n,4640*n,sum(s*s for s in PANELS)*n)
    elif mode=="ask-panels":
        counts=(0,n,4*n,limit)
    for count in counts:
        first = single(out, runtime, mode, teacher, group, count)
        other = single(
            out, runtime, mode, teacher, dict(reversed(list(group.items()))), count
        )
        if first != other:
            raise ValueError(
                (
                    mode,
                    count,
                    first[0] != other[0],
                    [k for k in group if first[1][k] != other[1][k]],
                )
            )
        if mode!="ask-cost" and values and first[0][: len(values[-1]["requests"])] != values[-1]["requests"]:
            raise ValueError("request ranking depends on budget")
        values.append(
            {
                "count": count,
                "requests": first[0],
                "glyphs": n,
                "compared": 2 * first[2],
                "unresolved": first[3],
            }
        )
        print(mode, count, 2 * first[2], "compared", first[3], "unresolved", flush=True)
    save_json(out / f"{mode}.json", values)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("runtime", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--modes", nargs="+", choices=PROFILES, default=list(PROFILES))
    a = p.parse_args()
    torch.set_num_threads(1)
    a.out.mkdir(parents=True, exist_ok=True)
    for mode in a.modes:
        verify(a.root, a.runtime, a.out, mode)

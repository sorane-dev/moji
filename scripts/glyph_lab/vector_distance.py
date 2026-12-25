"""Length-weighted geometric fidelity between actual OTF and teacher curves.

The native outlines are only used here, after selection. All measurements
use units of 1/1000 em and unhinted ink with non-zero winding. The boundary
integral and distances operate on adaptively flattened curves. This makes
the comparison independent of a particular display size and rasterizer.
"""

import argparse
import gzip
import json
import subprocess
import tempfile
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from comparison import read
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import compile_otf
from prepare import ROOT, digest
from qa_data import load

TOOL = ROOT / "target/release/examples/glyph_boundary"
CACHE = {
    "native": None,
    "one": ("confidence", "q000"),
    "two": ("confidence", "q100"),
    "four": ("confidence", "q300"),
    "cells": ("cells", "q000"),
    "raw512": ("large-input", "raw512"),
    "fine1": ("large-input", "fine1"),
    "fine5": ("large-input", "fine5"),
    "fusion1": ("fusion", "fusion1"),
    "display13": ("display", "display13"),
    "press13": ("press", "press13"),
}
SAMPLE = (
    "mean",
    "p95",
    "p99",
    "peak",
    "above_one",
    "above_two",
    "angle",
    "vector_iou",
    "length_ratio",
    "area_ratio",
    "commands_in",
    "commands_out",
)


def query(ref, out, ids, *, ref_face=0, out_face=0):
    if not ids or not all(a > 0 and b > 0 for a, b in ids):
        raise ValueError("empty glyph mapping")
    request = {
        "reference": str(ref),
        "candidate": str(out),
        "reference_face": ref_face,
        "candidate_face": out_face,
        "glyphs": ids,
    }
    result = json.loads(
        subprocess.check_output([TOOL], input=json.dumps(request).encode())
    )
    if len(result) != len(ids):
        raise ValueError("not all glyphs compared")
    for r in result:
        r["length_ratio"] = r["candidate_length"] / r["reference_length"]
        r["area_ratio"] = r["candidate_area"] / r["reference_area"]
        r["commands_in"], r["commands_out"] = r["commands"]
        if not all(np.isfinite(r[k]) for k in SAMPLE) or not (
            0 <= r["vector_iou"] <= 1
        ):
            raise ValueError("invalid outline statistics")
    return result


def aggregate(rows):
    return {
        k: {
            "mean": float(np.mean(x)),
            "median": float(np.median(x)),
            "p05": float(np.quantile(x, 0.05)),
            "p95": float(np.quantile(x, 0.95)),
            "max": float(max(x)),
        }
        for k in SAMPLE
        if (x := [r[k] for r in rows])
    }


def review(source, gids, target, ids, *, ref_face=0):
    f = ft.Face(str(target))
    pairs = [[int(g), f.get_char_index(0xF0000 + i)] for i, g in enumerate(gids)]
    if len({b for _, b in pairs}) != len(ids):
        raise ValueError("bad proof cmap")
    results = query(source, target, pairs, ref_face=ref_face)
    for r, k in zip(results, ids, strict=True):
        r["id"] = k
    return results


def paths(root, part, key, ordering, n, ids, font):
    if key not in CACHE:
        raise ValueError("unknown experiment")
    if key == "native":
        return None
    directory, label = CACHE[key]
    folder = root / directory / part
    data = read(folder / f"{label}.json")
    if (
        data["ordering"] != ordering
        or [v["id"] for v in data["rows"]] != ids
        or data["grid"] not in (1000, 2048, 4096)
    ):
        raise ValueError("different source glyphs")
    with gzip.open(folder / f"{label}.json.gz", "rt") as handle:
        batch = json.load(handle)
    if len(batch["paths"]) != n:
        raise ValueError("different outline count")
    _, cost, _ = compile_otf(
        batch,
        (),
        font_args=["--upem", str(data["grid"]), "--no-simplify"],
        font_output=font,
    )
    if cost != data["bytes"]:
        raise ValueError("recompiled font size changed")
    return digest(folder / f"{label}.json.gz")


def audit(root, part, methods):
    rows, teacher, signature = load(root, part)
    src = (
        ACGJM
        if part in ("gj", "scale_gj", "cal_gj", "view_gj", "integral_gj")
        else IPAMJ
    )
    n = len(rows)
    out = root / "vector" / part
    out.mkdir(parents=True, exist_ok=True)
    if ft.Face(str(src)).get_name_index(teacher.ids[0].encode()) != teacher.gids[0]:
        raise ValueError("unexpected vector source")
    for key in methods:
        start = monotonic()
        with tempfile.TemporaryDirectory() as tmp:
            font = Path(tmp) / "audit.otf"
            data = paths(root, part, key, signature, n, teacher.ids, font)
            if key == "native":
                raw = query(src, src, [[i, i] for i in teacher.gids])
                for r, k in zip(raw, teacher.ids, strict=True):
                    r["id"] = k
                    if r["peak"] > 1e-6 or r["vector_iou"] < 1 - 1e-9:
                        raise ValueError("inconsistent self distance")
            else:
                raw = review(src, teacher.gids, font, teacher.ids)
            report = {
                "mode": key,
                "ordering": signature,
                "binary": digest(TOOL),
                "source": digest(src),
                "paths": data,
                "font": digest(font) if data else digest(src),
                "rows": raw,
                "metrics": aggregate(raw),
                "n": n,
            }
        if part == "gj":
            flag = [r["cursive"] for r in rows]
            report["cursive"] = aggregate(
                [r for r, y in zip(raw, flag, strict=True) if y]
            )
            report["regular"] = aggregate(
                [r for r, y in zip(raw, flag, strict=True) if not y]
            )
        save_json(out / f"{key}.json", report)
        worst = sorted(raw, key=lambda a: -a["peak"])[:4]
        print(
            part,
            key,
            n,
            [
                (k, round(report["metrics"][k]["mean"], 6))
                for k in ("mean", "p95", "peak", "above_one", "vector_iou", "angle")
            ],
            [(r["id"], round(r["peak"], 3)) for r in worst],
            round(monotonic() - start, 1),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "part",
        choices=(
            "gj",
            "ivs",
            "scale_gj",
            "cal_gj",
            "cal_validation",
            "view_gj",
            "view_test",
            "integral_gj",
            "integral_ivs",
        ),
    )
    p.add_argument("methods", choices=CACHE, nargs="+")
    a = p.parse_args()
    audit(a.root, a.part, a.methods)

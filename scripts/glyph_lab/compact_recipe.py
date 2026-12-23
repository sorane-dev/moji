"""Rebuild Duo Compact. Use --fit for the full motion transfer and audit,
or --masters and --keep to package a supplied set of editable points.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from compact_build import make
from fit_roster import PIN, require
from pan_plan import digest, store

LAB = Path(__file__).resolve().parent
GROUPS = ("GJ", "MJ")
WEIGHTS = (300, 400, 473, 500, 600, 700)


def run(*parts):
    subprocess.run(list(map(str, parts)), check=True)


def compile_tools(tools, names):
    tools.mkdir(parents=True, exist_ok=True)
    ft = subprocess.check_output(["pkg-config", "--cflags", "--libs", "freetype2"], text=True).split()
    for name in names:
        run(
            os.environ.get("CXX", "g++"),
            "-std=c++17",
            "-fopenmp",
            "-O3",
            "-ffp-contract=off",
            "-Wall",
            "-Wextra",
            "-Werror",
            LAB / f"compact_{name}.cc",
            *ft,
            "-o",
            tools / name,
        )


def rebuild(fonts, work, jobs, fit=False, masters=None, keep=None):
    fonts = fonts.resolve()
    for name in ("ipamjm.ttf", "acgjm.ttf", "duo.otc"):
        require(digest(fonts / name) == PIN[name], "wrong font " + name)
    require(jobs >= 1, "thread count")
    os.environ["OMP_NUM_THREADS"] = str(jobs)
    work = work.resolve()
    work.mkdir(exist_ok=True, parents=True)
    tools = work / "bin"
    compile_tools(tools, ["sfnt", "native", "eval", "tune", "audit"] if fit else ["sfnt"])

    def build(points, folder, choice):
        print("Compiling", folder.name, flush=True)
        for group in GROUPS:
            if choice is None:
                args = ["5461", "-1", "ALL"]
            else:
                args = ["4735", "0", choice / (group + ".keep") if choice != "linear" else "LINEAR"]
            run(tools / "sfnt", points / f"{group}.bgv", folder / group, *args)
        return make(fonts, folder, folder / "bundle")

    if fit:
        require(not (masters or keep), "choose either fit or existing master streams")
        initial = work / "fit"
        ready = work / "motion"
        initial.mkdir(exist_ok=True)
        ready.mkdir(exist_ok=True)
        for g in GROUPS:
            ref = "acgjm.ttf" if g == "GJ" else "ipamjm.ttf"
            run(
                tools / "native",
                fonts / ref,
                fonts / "duo.otc",
                int(g == "GJ"),
                initial / f"{g}.bgv",
                2048,
                1,
                0.012,
            )
            run(tools / "tune", initial / f"{g}.bgv", ready / f"{g}.bgv", 25)
        for name, mode in (("full", None), ("linear", "linear")):
            stage = work / name
            file = build(ready, stage, mode)
            (stage / "quality").mkdir(exist_ok=True)
            for g in GROUPS:
                ref = "acgjm.ttf" if g == "GJ" else "ipamjm.ttf"
                run(
                    tools / "eval",
                    file,
                    fonts / "duo.otc",
                    fonts / ref,
                    int(g == "GJ"),
                    128,
                    0,
                    stage / "quality" / f"Compact-{g}-128-0.bin",
                    *WEIGHTS,
                )
        keep = work / "choice"
        run(sys.executable, LAB / "compact_choose.py", work / "full", work / "linear", keep)
        initial_audit = work / "axis"
        folder = initial_audit
        file = build(ready, folder, keep)
        for level in [1, 6, None]:
            for g in GROUPS:
                subset = [ready / f"{g}.bgv.mask"] if folder != initial_audit else []
                run(tools / "audit", file, int(g == "GJ"), 1, 1, folder / f"{g}.tsv", *subset)
            if level is None:
                require(
                    all((folder / f"{g}.tsv.pairs").stat().st_size == 0 for g in GROUPS),
                    "unresolved contacts",
                )
                break
            next_pass = work / f"adjust-{level}"
            next_pass.mkdir(exist_ok=True)
            for g in GROUPS:
                run(
                    tools / "tune",
                    ready / f"{g}.bgv",
                    next_pass / f"{g}.bgv",
                    1,
                    folder / f"{g}.tsv.pairs",
                    keep / f"{g}.keep",
                    level,
                )
            ready = folder = next_pass
            file = build(ready, folder, keep)
        masters = work / "masters"
        for g in GROUPS:
            run(
                sys.executable,
                LAB / "compact_finish.py",
                ready / f"{g}.bgv",
                initial_audit / f"{g}.tsv",
                masters / f"{g}.bgv",
            )
    require(masters is not None and keep is not None, "need --masters and --keep")
    compact = build(masters, work, keep)
    screen = make(fonts, work, work / "bundle", True)
    require(max(p.stat().st_size for p in (compact, screen)) <= 128_000_000, "oversized OTC")
    store(work / "outputs.json", {p.name: digest(p) for p in (compact, screen)})
    return compact, screen


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fonts", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--fit", action="store_true")
    p.add_argument("--masters", type=Path)
    p.add_argument("--keep", type=Path)
    rebuild(**vars(p.parse_args()))

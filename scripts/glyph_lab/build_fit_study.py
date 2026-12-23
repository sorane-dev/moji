"""Build the two private, reproducible fit-gap views from released fonts.

No global font registration, remote upload, or edits to the audit database.
Use a separate work directory. Measurements can be resumed after interruption.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from fit_compact import COMPACT, create
from fit_roster import PIN, generate, require
from fit_validate import verify
from pan_plan import digest, read, store

LAB = Path(__file__).resolve().parent
WEB = LAB.parents[1] / "site/public/fit-gap/compare"


def run(*parts):
    subprocess.run([str(p) for p in parts], check=True)


def build(fonts, audit, freetype, work, jobs, node):
    require(jobs >= 1, "number of threads")
    os.environ["OMP_NUM_THREADS"] = str(jobs)
    work = work.resolve()
    tools = work / "tools"
    tools.mkdir(parents=True, exist_ok=True)
    for name, token in {**PIN, **COMPACT}.items():
        require(digest(fonts / name) == token, "font digest mismatch " + name)
    wasm = tools / "fit.wasm"
    run("bash", LAB / "build_fit_raster.sh", freetype, tools / "wasm", wasm)
    flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "freetype2"], text=True).split()
    run(
        os.environ.get("CXX", "g++"),
        "-std=c++17",
        "-fopenmp",
        "-O3",
        "-Wall",
        "-Wextra",
        "-Werror",
        LAB / "fit_axis.cc",
        *flags,
        "-o",
        tools / "fit_axis",
    )
    for name, pins, sizes in [("compare", PIN, [24, 128]), ("compact", COMPACT, [16, 24, 32, 128])]:
        base = tools / name
        base.mkdir(exist_ok=True)
        for key in pins:
            dest = base / key
            if not dest.exists():
                dest.symlink_to((fonts / key).resolve())
            require(digest(dest) == pins[key], "mismatched link")
        require((base / "compact.otc").exists() == (name == "compact"), "unexpected profile")
        root = work / name
        if name == "compare":
            generate(base, audit, root)
        else:
            create(work / "compare", base, root)
        shutil.copyfile(wasm, root / "fit.wasm")
        state = {
            "roster": digest(root / "roster.json"),
            "wasm": digest(wasm),
            "binary": digest(tools / "fit_axis"),
            "pairs": digest(root / "pairs.txt"),
        }
        if (base / "state.json").exists():
            require(read(base / "state.json") == state, "input or build changed, use a new work directory")
        elif (root / "metrics").exists():
            raise ValueError("untracked measurements")
        store(base / "state.json", state)
        n = len(read(root / "roster.json")["rows"])
        for px in sizes:
            target = root / "metrics" / str(px)
            todo = [i for i in range(300, 701) if not (target / f"{i}.bin").exists()]
            if todo:
                run(tools / "fit_axis", base, root / "pairs.txt", target, px, *todo)
            require(
                all((target / f"{w}.bin").stat().st_size == 30 * n for w in range(300, 701)), "frame size"
            )
        run(node, LAB / "fit_pages.mjs", base, root)
        run(sys.executable, LAB / "check_fit_render.py", base, root)
        run(node, LAB / "fit_check_pages.mjs", root)
        verify(root, linked=True)
        shutil.copyfile(freetype / "docs/FTL.TXT", root / "FTL.TXT")
        for p in WEB.iterdir():
            if p.suffix in (".css", ".html", ".mjs"):
                shutil.copyfile(p, root / p.name)
    print("Local data and renderers checked in", work)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("fonts", "audit", "freetype", "work"):
        p.add_argument(name, type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--node", default="node")
    build(**vars(p.parse_args()))

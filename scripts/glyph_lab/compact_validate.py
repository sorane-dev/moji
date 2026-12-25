"""Run independent, full-font comparison on a pair of rebuilt OTCs."""

import argparse
import os
import subprocess
from pathlib import Path

from fontTools.ttLib import TTFont

from compact_layout import verify
from compact_recipe import compile_tools, run
from compact_report import GROUPS, ORIGINALS, VARIANTS, WEIGHTS, summarize
from compact_specimen import make
from fit_roster import require
from pan_plan import reach


def review(fonts, work, sources, ots, pango, jobs):
    require(jobs > 0, "thread count")
    os.environ["OMP_NUM_THREADS"] = str(jobs)
    tools = work / "bin"
    compile_tools(tools, ["eval", "default", "audit"])
    bundle = work / "bundle"
    make(bundle, bundle / "specimen.html")
    q = work / "quality"
    h = work / "health"
    h.mkdir(exist_ok=True)
    q.mkdir(exist_ok=True)
    for v in VARIANTS:
        path = bundle / f"BunsenMincho-Duo-{v}-VF.otc"
        verify(fonts, path, ots, q / f"{v}-layout.json")
        for i, g in enumerate(GROUPS):
            original = fonts / ORIGINALS[i]
            cleaned = q / f"{v}-{g}.sanitized.ttf"
            run(ots, path, cleaned, i)
            with TTFont(cleaned, lazy=True) as a, TTFont(path, lazy=True, fontNumber=i) as b:
                require(
                    reach(a) == reach(b) and all(k in a for k in ("avar", "fvar", "gvar", "STAT")),
                    "OTS dropped data",
                )
            cleaned.unlink()
            with (q / f"{v}-{g}-default.tsv").open("wb") as stream:
                subprocess.run(
                    [
                        tools / "default",
                        path,
                        original,
                        str(i),
                        "12",
                        "14",
                        "16",
                        "20",
                        "24",
                        "32",
                        "48",
                        "128",
                    ],
                    stdout=stream,
                    check=True,
                )
            if v == "Compact":
                run(tools / "audit", path, i, 1, 1, h / f"{g}-1-1.tsv")
            hints = int(v == "Screen")
            for px in [12, 14, 16, 20, 24, 32, 48] if hints else [16, 24, 48, 128]:
                run(
                    tools / "eval",
                    path,
                    fonts / "duo.otc",
                    original,
                    i,
                    px,
                    hints,
                    q / f"{v}-{g}-{px}-{hints}.bin",
                    *WEIGHTS,
                )
        run(
            pango,
            Path(__file__).with_name("duo_otc_specimen.py"),
            path,
            q / f"Pango-{v}",
            "--variant",
            v,
            "--sources",
            sources / "GJ/sources.tsv",
        )
    summarize(fonts, work, q / "report.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("fonts", "work", "sources", "ots"):
        p.add_argument(key, type=Path)
    p.add_argument("--pango", default="/usr/bin/python3", help="Python with Pango, GI and Cairo")
    p.add_argument("--jobs", type=int, default=4)
    review(**vars(p.parse_args()))

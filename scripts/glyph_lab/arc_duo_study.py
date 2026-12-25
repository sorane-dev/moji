"""Small-screen comparison of the two published v0.11.0 Duo OTCs.

A separate, optional study. No Duo data is used in the Pan-CJK build.
"""

import argparse
import os
from pathlib import Path

import numpy as np
from arc_app_text import DUO
from arc_counter_report import THRESHOLDS, metadata, read_counts, summarize
from arc_recipe import compile_tools, run
from fit_roster import require
from pan_plan import digest, store


def study(compact, screen, dest, tools):
    dest.mkdir(parents=True, exist_ok=True)
    files = {"Compact": compact, "Screen": screen}
    result = {name: metadata(file, 0) for name, file in files.items()}
    for name, sha in DUO.items():
        require(result[name]["sha256"] == sha, "wrong Duo edition")
    for i, (g, n) in enumerate((("MJ", 61349), ("GJ", 9420))):
        for edition in files:
            result[edition]["faces"][g] = {}
        for cutoff in THRESHOLDS if i else (128,):
            original = None
            for name, font in files.items():
                out = dest / f"{name}-{i}{'' if cutoff == 128 else '-' + str(cutoff)}.tsv"
                if tools is not None:
                    run(tools / "arc_counters", font, i, 0, cutoff, out)
                ids, a = read_counts(out, n)
                if original is None:
                    original = (ids, a)
                # Unhinted, auto Normal and auto Light must use the same geometry.
                require(
                    np.array_equal(original[0], ids) and np.array_equal(original[1][:, :, :3], a[:, :, :3]),
                    "Duo reference or automatic policies differ",
                )
                result[name]["faces"][g][cutoff] = dict(sizes=summarize(a), data=digest(out))
    store(dest / "duo-counters.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("compact", "screen", "dest"):
        p.add_argument(key, type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--tools", type=Path)
    a = p.parse_args()
    os.environ["OMP_NUM_THREADS"] = str(a.jobs)
    tools = a.tools or a.dest / "bin"
    if not a.tools:
        compile_tools(tools, ["arc_counters"])
    study(a.compact, a.screen, a.dest, tools)

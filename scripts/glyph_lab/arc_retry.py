"""Select unusually demanding glyphs for a tighter fit, without changing coverage."""

import argparse
from pathlib import Path

import numpy as np
from arc_build import GROUPS
from arc_select import open_bank, pools
from fit_roster import require


def retry(root, style, tags, dest, mode):
    dest.mkdir(exist_ok=True, parents=True)
    if mode == "exception":
        for group in GROUPS:
            d = root / tags[0] / (style + "-" + group)
            bank = open_bank(d)
            counters = np.loadtxt(d / "counters.tsv", skiprows=1, dtype=int, ndmin=2)
            require(np.array_equal(bank.gid, counters[:, 0]), "mismatched counters")
            risk = bank.status < 0
            low = bank.score.min(1) < 65534 * (0.989 if style == "Mincho" else 0.9925)
            white = np.abs(counters[:, 1:]).max(1) >= 2
            selected = risk | low | white
            selected.astype("u1").tofile(dest / (group + ".mask"))
            print(style, group, "exception", risk.sum(), low.sum(), white.sum(), selected.sum())
    elif mode == "miss":
        for group, p in pools(root, style, tags).items():
            missing = p.misses()
            missing.astype("u1").tofile(dest / (group + ".mask"))
            print(style, group, "no candidate", missing.sum())
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic"])
    p.add_argument("dest", type=Path)
    p.add_argument("mode", choices=["exception", "miss"])
    p.add_argument("tags", nargs="+")
    retry(**vars(p.parse_args()))

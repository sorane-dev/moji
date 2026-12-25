"""All integer weights for GJ, including the first fit-gap proof.

The reference list contains only published GJ identifiers, scalar values,
glyph indices and the flag for membership of the original filtered list.
No font outlines are copied from the earlier proof.
"""

import csv
from pathlib import Path

import freetype as ft
import numpy as np
from arc_build import COUNTS, SOURCE
from compact_choose import WEIGHTS, measurements
from fit_roster import require
from pan_plan import digest, store

PRIORITY = Path(__file__).with_suffix(".tsv")
PIN = "f935898c4efb4c89bb29eceb17e711fa370524e5a751c40290e3ff2ca5943aa4"
FILTERED_OUT = {"GJ001808", "GJ002662", "GJ006030"}
AXIS = tuple(range(300, 701))
SIZES = (24, 128)


def priority(font):
    require(digest(PRIORITY) == PIN, "different priority roster")
    face = ft.Face(str(font), index=1)
    require(face.num_glyphs == COUNTS[1], "different GJ member")
    with PRIORITY.open(encoding="ascii") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    selected = {}
    for row in rows:
        cp = int(row["unicode"][2:], 16)
        gid = int(row["gid"])
        require(
            gid > 1 and face.get_char_index(cp) == gid and row["fit_gap"] in ("0", "1"),
            "wrong GJ character",
        )
        selected[gid] = row["gj"], int(row["fit_gap"])
    require(
        len(rows) == len(selected) == len({a for a, _ in selected.values()}) == 2709, "missing proof GID"
    )
    require({name for name, show in selected.values() if not show} == FILTERED_OUT, "filter mismatch")
    return selected


def masks(roster):
    earlier = sorted(roster)
    shown = [g for g in earlier if roster[g][1]]
    return dict(all=np.arange(2, COUNTS[1]), early=np.asarray(earlier), fit_gap=np.asarray(shown))


def describe(scores, ids):
    data = scores[:, ids]
    i, j = np.unravel_index(data.argmin(), data.shape)
    return dict(
        glyphs=len(ids),
        samples=data.size,
        mean=float(data.mean() / 65534),
        minimum=float(data[i, j] / 65534),
        p01=float(np.percentile(data, 1) / 65534),
        worst_gid=int(ids[j]),
        worst_wght=AXIS[i],
        by_weight={
            w: dict(
                mean=float(row.mean() / 65534),
                minimum=float(row.min() / 65534),
                worst_gid=int(ids[row.argmin()]),
            )
            for row, w in zip(data, AXIS, strict=True)
        },
    )


def report(folder, style, old):
    font = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    qa = folder / "qa"
    sets = priority(font)
    require(sets == priority(old) and digest(old) == SOURCE[style], "different priority glyphs")
    info = dict(
        sha256=digest(font),
        source=SOURCE[style],
        roster=PIN,
        denominator=65534,
        range=[300, 700],
        filter_exclusions=sorted(FILTERED_OUT),
        sizes={},
    )
    for px in SIZES:
        data = measurements(qa / f"GJ-axis-{px}.bin", AXIS)
        require(data.shape == (len(AXIS), COUNTS[1]), "bad GJ axis scan")
        require(np.all((data[:, 2:]["blank"] & 3) == 0), "blank GJ")
        shared = measurements(qa / f"GJ-{px}.bin")
        require(np.array_equal(data[[AXIS.index(w) for w in WEIGHTS]], shared), "GJ weight scan drift")
        scores = data["iou"][:, :, 0]
        require(np.all((scores[:, 2:] > 0) & (scores[:, 2:] <= 65534)), "bad GJ overlap")
        result = {label: describe(scores, ids) for label, ids in masks(sets).items()}
        output = qa / f"GJ-axis-{px}.tsv"
        np.savetxt(
            output,
            np.column_stack((np.arange(2, COUNTS[1]), scores[:, 2:].T)),
            delimiter="\t",
            fmt="%d",
            header="gid\t" + "\t".join(map(str, AXIS)),
            comments="",
        )
        result["table"] = digest(output)
        info["sizes"][px] = result
    store(qa / "gj.json", info)
    return info

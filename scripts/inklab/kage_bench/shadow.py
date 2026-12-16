"""Build a private whole GJ volume after applying review-only suggestions.

The build reuses normal glyph lookup, public patch preconditions, the source
dump, and the IVS/cmap logic. Verify that the control group remains unchanged.
"""

from argparse import ArgumentParser
from pathlib import Path
import subprocess
import os

from fontTools.ttLib import TTFont

from .probe import LAB, DUMP, ACGJM, IPAMJ, GOTHIC, MINCHO, DEFAULT, OVERLAY
from .readback import BINS, pair, SUFFIXES, SCRIPTS
from .signals import lines, single


def files(root, label, mode):
    fonts = list((root / label).glob("*.ttf"))
    if len(fonts) != 1:
        raise ValueError(fonts)
    return fonts[0].with_suffix(SUFFIXES[mode])


def run(o):
    folder = LAB / "proposals" / o.run
    changes = [r for r in single(folder / "chosen.json") if r["selected"]]
    active = {r["gj"]: r for r in changes}
    controls = lines(LAB / "gj/audit.jsonl")
    cp = {r["gj"]: r["cp"] for r in controls}
    for index, (label, short) in enumerate(SCRIPTS.items()):
        path = folder / label
        path.mkdir(exist_ok=True)
        params = {"gothic": o.repo / GOTHIC, "regular": o.repo / MINCHO}.get(
            label, LAB / (label + ".json")
        )
        cmd = [
            LAB / "paired",
            "build-font",
            "--dump",
            o.dump,
            "--ipamj",
            IPAMJ,
            "--acgjm",
            ACGJM,
            "--ai-catalog",
            folder / "shadow.json",
            "--overlay-kage",
            o.repo / OVERLAY,
            "--params",
            params,
            "--style",
            "gothic" if label == "gothic" else "mincho",
            "--set",
            "gj",
            "--verify",
            "true",
            "--out",
            path / "GJ.ttf",
        ]
        if not o.reuse:
            subprocess.run(
                cmd, env=dict(os.environ, INKLAB_WEIGHT=label, INKLAB_INSPECT="0"), check=True
            )
        for j, mode in enumerate(["ttf", "cff"]):
            target = files(folder, label, mode)
            with TTFont(target) as f, TTFont(pair(label, "GJ", mode)) as b:
                assert f.getGlyphOrder() == b.getGlyphOrder()
                assert f.reader["cmap"] == b.reader["cmap"]
                wanted = {f.getBestCmap()[cp[k]] for k in active}
                if mode == "ttf":
                    changed = {
                        name for name in f.getGlyphOrder() if f["glyf"][name] != b["glyf"][name]
                    }
                else:
                    c = f["CFF "].cff.topDictIndex[0]
                    c0 = b["CFF "].cff.topDictIndex[0]
                    changed = {
                        name
                        for name in f.getGlyphOrder()
                        if c.CharStrings[name].bytecode != c0.CharStrings[name].bytecode
                    }
                if not changed <= wanted:
                    raise ValueError(f"spill: {sorted(changed - wanted)[:10]}")
            target_prefix = folder / f"{mode}-{short}"
            subprocess.run(
                [BINS / "printed", LAB / "gj/audit.jsonl", ACGJM, target, target_prefix], check=True
            )
            printed = lines(target_prefix.with_suffix(".jsonl"))
            prior = lines((LAB / "gj" / f"{mode}-{short}").with_suffix(".jsonl"))
            for row, b, a in zip(controls, prior, printed, strict=True):
                name = row["gj"]
                assert a["name"] == b["name"] == row["name"]
                if name not in active:
                    assert a == b, name
                else:
                    check = active[name]["after"][index][j + 2]
                    assert abs(a["iou"] - check[7]) < 1e-12
                    assert [
                        a["topology"][s]
                        for s in ["missing_marks", "opened_counters", "new_counters", "cc_diff"]
                    ] == check[:4]
            print(
                label,
                mode,
                len(changed),
                "changed",
                len(wanted),
                "expected",
                len(printed),
                "reread",
                flush=True,
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--reuse", action="store_true")
    run(p.parse_args())

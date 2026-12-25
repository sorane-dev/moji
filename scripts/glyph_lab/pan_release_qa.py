"""Run audit probes on delivery binaries and bind the reports to their hashes.

The passed stage contains masters and compiled OTF / OTC files. The exhaustive
axis check is separate so it can be parallelized by face using pan_certify.
"""

import argparse
import subprocess
from pathlib import Path

import duo_fidelity
import duo_regression
import pan_delivery
import pan_readability
from pan_identical import compare_files
from pan_package import guard
from pan_plan import GROUPS, digest, sources, store


def audit(src, stage, cli, ots, style, baseline=None):
    duo = style == "Duo"
    root = stage / "duo" if duo else src
    pub = stage / "compiled"
    masters = stage / "masters"
    dest = stage / "audit"
    dest.mkdir(exist_ok=True, parents=True)
    base = pub / style
    stem = "BunsenMinchoDuo-MJ" if duo else f"Bunsen{style}-PanCJK"
    pair = {}
    for variant, mode, suffix in (("regular", "static", ""), ("variable", "vf", "-VF")):
        target = base / (stem + suffix + (".otf" if duo else ".otc"))
        pair[variant] = digest(target)
        for index, group in enumerate(("MJ",) if duo else GROUPS):
            cmd = [
                cli,
                "intrinsic-audit",
                "--font",
                target,
                "--face-index",
                str(index),
                "--style",
                "mincho" if duo else style.lower(),
                "--max-glyphs",
                "400",
                "--aperture-limit",
                "120",
                "--out-json",
                dest / f"{style.lower()}-{mode}_{group.lower()}.json",
            ]
            subprocess.run(cmd, check=True)
    pan_delivery.run(root, masters, pub, dest, ots, style)
    if duo:
        duo_fidelity.inspect(root, pub, dest / "duo-fidelity.json")
        duo_regression.compare(
            root, masters, pub, stage / "initial-check/Duo/MJ/report.json", dest / "duo-corrections.json"
        )
        return
    previous = sources(src)[style]
    if style == "Mincho":
        baseline = baseline or (src / "base/BunsenMincho-PanCJK-VF.otc")
        guard(
            digest(baseline) == "e48cf5384fd91d24c53c97a746d07c6df0408c776b4b2b9084f9af4f7b283be5",
            "expected the original v0.9.0 Mincho VF collection",
        )
        pan_readability.measure(
            sources(src)["gj"], baseline, base / (stem + "-VF.otc"), dest / "gj-sizes.json"
        )
    compare_files(
        src / "pan/plan-MJ.json",
        base / f"Bunsen{style}-MJ-VF.otf",
        previous,
        style,
        "MJ",
        True,
        dest / f"{style.lower()}-mj-variants.json",
    )
    store(masters / style / "collection.json", {"style": style, "compiled": pair})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("src", "stage", "cli", "ots"):
        p.add_argument(key, type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic", "Duo"])
    p.add_argument("--baseline", type=Path, help="v0.9.0 Mincho VF collection")
    audit(**vars(p.parse_args()))

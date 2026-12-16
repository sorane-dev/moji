#!/usr/bin/env python3
"""Reproduce the optional terminal experiments without modifying the catalog.

Run from the repository root with the feature-enabled release moji-kage.
Each invocation takes a NEW output directory. Nothing is downloaded,
registered, installed, submitted for approval or written to a source file.
"""

import argparse
import json
import subprocess
import sys
from hashlib import file_digest
from pathlib import Path

from finish_plan import require

CAT = "crates/moji-kage-editor/public/gj-catalog.json"
PATCHES = "data/public-kage-patches.json"
MINCHO = "presets/mincho-v6.json"
GOTHIC = "presets/gothic-v4.json"
TYPES = ["--mincho-params", MINCHO, "--gothic-params", GOTHIC]
FORMATS = ("ttf", "otf")
SUFFIX = {
    "current": "",
    "light": "-Light",
    "medium": "-Medium",
    "book": "-Book",
    "book-light": "-Light-Book",
    "book-medium": "-Medium-Book",
    "wide": "-Wide",
}
BASE = {
    "book": "current",
    "book-light": "light",
    "book-medium": "medium",
    "wide": "current",
}


CUTS = {
    "-light": ("light", "-Light"),
    "": ("current", ""),
    "-medium": ("medium", "-Medium"),
}
PANEL = {
    "book-" + mode + cut: (base, prefix + "-Book" + mode.title())
    for cut, (base, prefix) in CUTS.items()
    for mode in ("combined", "frame")
}
BASE.update({k: v[0] for k, v in PANEL.items()})
SUFFIX.update({k: v[1] for k, v in PANEL.items()})


def run(*args):
    print("+", *args, flush=True)
    subprocess.run(args, check=True)


def script(name, *args):
    run(sys.executable, Path(__file__).with_name(name + ".py"), *args)


def file_hash(file):
    with open(file, "rb") as f:
        return file_digest(f, "sha256").hexdigest()


def definitions(options, inputs):
    out = options.out
    report, checks, proofs = out / "results.json", out / "grids.json", out / "proofs"
    figures = [item for name in options.glyph for item in ("--glyph", name)]
    run(
        options.cli,
        "review-definitions",
        *inputs,
        *TYPES,
        "--out",
        report,
        "--proofs-dir",
        proofs,
        *figures,
    )
    script("check_definition_prints", report, proofs, options.acgjm, checks, "--extra")
    script("definition_draft", CAT, report, checks)
    links = (
        ["--originals", options.originals, options.acgjm] if options.originals else []
    )
    script("definition_sheet", CAT, report, checks, proofs, out / "book", *links)


def design(key):
    args = []
    if key.endswith(("light", "medium")):
        args.extend(["--weight", key.split("-")[-1]])
    if key in BASE:
        args.extend(["--finish", key.removesuffix("-light").removesuffix("-medium")])
    return args


def family(options, inputs):
    root = options.out
    audit, fonts, plans = root / "audit", root / "fonts", root / "plans"
    inputs.extend(["--ipamj", options.ipamj, "--overlay-kage", PATCHES])

    def face(path, key, bucket, fmt):
        return fonts / path / f"BunsenMincho{SUFFIX[key]}-{bucket}.{fmt}"

    def build(path, key):
        folder = fonts / path
        folder.mkdir(parents=True, exist_ok=True)
        args = design(key)
        if path != "next":
            args.extend(["--finish-plan", plans / path / (key + ".json")])
        audit_cmd = [
            options.cli,
            "quality-audit",
            *inputs,
            *TYPES,
            "--by-glyph",
            "--out-dir",
        ]
        run(*audit_cmd, audit / path / key, *args)
        for fmt in FORMATS:
            run(
                options.cli,
                "build-font",
                *inputs,
                "--params",
                MINCHO,
                "--style",
                "mincho",
                "--set",
                "all",
                "--verify",
                "true",
                "--format",
                fmt,
                # Keep the outline study independent of the CFF raster hints.
                *(["--cff-hinting", "none"] if fmt == "otf" else []),
                "--out",
                folder,
                "--manifest",
                folder / f"{key}-{fmt}.json",
                *args,
            )
            run(
                *audit_cmd,
                audit / (path + "-" + fmt) / key,
                "--proof-mj",
                face(path, key, "MJ", fmt),
                "--proof-gj",
                face(path, key, "GJ", fmt),
            )

    def independent(path, key):
        base = BASE[key]
        location = plans / ("auxiliary" if path == "next" else path + "/grids")
        extra = [] if path == "next" else ["--verify"]
        script(
            "check_finish_prints",
            options.acgjm,
            audit / "next" / base,
            *(face("next", base, "GJ", fmt) for fmt in FORMATS),
            *(face(path, key, "GJ", fmt) for fmt in FORMATS),
            location / (key + ".json"),
            *extra,
        )

    def select(path, key, verify):
        folder = plans / path
        folder.mkdir(parents=True, exist_ok=True)
        base = BASE[key]
        args = ["--hold", plans / "auxiliary" / (key + ".json")]
        args.extend(
            ["--report", folder / (key + ("-check.json" if verify else "-report.json"))]
        )
        if path == "exact":
            args.append("--strict")
        if path in {"family", "joint"}:
            args.extend(["--hold", plans / path / "family.json"])
        if verify:
            args.extend(["--verify", audit / path / key])
        for fmt in FORMATS:
            src = audit / ("next-" + fmt)
            args.extend(["--print", src / base, src / key])
            if verify:
                args.append(audit / (path + "-" + fmt) / key)
        script(
            "finish_plan",
            audit / "next" / base,
            audit / "next" / key,
            folder / (key + ".json"),
            *args,
        )

    for key in SUFFIX:
        if key in PANEL:
            continue
        build("next", key)
        if key in BASE:
            independent("next", key)
            for path in ["proof", "exact"] if key == "book" else ["proof"]:
                select(path, key, False)
                build(path, key)
                select(path, key, True)
                independent(path, key)
    styles = ("book-light", "book", "book-medium")

    def order(path, series, keys, verify):
        extra = ["--verify"] if verify else []
        for fmt in FORMATS:
            for bucket in ("GJ", "MJ"):
                script(
                    "check_weight_order",
                    *(face(path, k, bucket, fmt) for k in keys),
                    root / "order" / path / f"{series}-{bucket}.{fmt}.json",
                    *extra,
                )

    order("next", "stock", ("light", "current", "medium"), True)
    order("next", "book", styles, False)
    order("proof", "book", styles, False)
    veto = plans / "family" / "family.json"
    script("hold_family", root, options.ipamj, options.acgjm, veto)
    if options.panel or json.loads(veto.read_bytes())["names"]:
        for key in styles:
            select("family", key, False)
            build("family", key)
            select("family", key, True)
            independent("family", key)
        order("family", "book", styles, True)
    if not options.panel:
        return
    # Three stand-alone controls have to pass the same proof independently
    # before an IVS family can opt into an alternative, including Book alone.
    combined = tuple("book-combined" + cut for cut in CUTS)
    for key in PANEL:
        build("next", key)
        independent("next", key)
        path = "combined" if key in combined else "frame"
        select(path, key, False)
        build(path, key)
        select(path, key, True)
        independent(path, key)
    order("combined", "book", combined, False)
    more = plans / "joint" / "family.json"
    script("hold_family", root, options.ipamj, options.acgjm, more, "--combined")
    for key in combined:
        select("joint", key, False)
        build("joint", key)
        select("joint", key, True)
        independent("joint", key)
    order("joint", "book", combined, True)

    def read_full(path):
        for key in combined:
            cut = BASE[key]
            script(
                "check_finish_prints",
                options.acgjm,
                audit / "next" / cut,
                *(face("next", cut, "GJ", fmt) for fmt in FORMATS),
                *(face(path, key, "GJ", fmt) for fmt in FORMATS),
                plans / path / "gj" / (key + ".json"),
                "--all-gj",
                *(["--verify"] if path == "press" else []),
            )
            for side in (256, 384, 512):
                script(
                    "check_mj_prints",
                    root,
                    options.ipamj,
                    plans / path / "mj" / f"{cut}-{side}.json",
                    "--policy",
                    path,
                    "--cut",
                    cut,
                    "--size",
                    side,
                )

    panels = list(options.panel)
    if "press" in panels:
        if "subset" in panels:
            panels.remove("subset")
        panels.insert(panels.index("press"), "subset")
    for path in panels:
        if path == "press":
            script("press_proof", root)
        else:
            script("select_finish", root, path, "--hold", veto, "--hold", more)
        for key in combined:
            build(path, key)
            independent(path, key)
            script("select_finish", root, path, "--verify", BASE[key])
        order(path, "book", combined, True)
        if path in ("subset", "press") and "press" in panels:
            read_full(path)
        if path == "press":
            script("press_proof", root, "--verify")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("task", choices=["definitions", "family"])
    cli.add_argument("out", type=Path)
    cli.add_argument("--cli", type=Path, default=Path("target/release/moji-kage"))
    cli.add_argument("--dump", type=Path, required=True)
    cli.add_argument("--acgjm", type=Path, required=True)
    cli.add_argument("--ipamj", type=Path, help="family only")
    cli.add_argument(
        "--glyph", action="append", default=[], help="definitions only, repeatable"
    )
    cli.add_argument(
        "--originals", type=Path, help="definitions only, official repertoire PDF"
    )
    cli.add_argument(
        "--panel",
        action="append",
        choices=["subset", "common", "press"],
        default=[],
        help="family only: compare by IVS family, require a common choice across weights, or add larger-grid verification of both volumes (press includes subset)",
    )
    opt = cli.parse_args()
    require(not opt.panel or opt.task == "family", "use --panel with family")
    require(len(set(opt.panel)) == len(opt.panel), "duplicate panel option")
    is_family = opt.task == "family"
    require(bool(opt.ipamj) == is_family, "pass --ipamj only for the family task")
    require(
        not is_family or not (opt.glyph or opt.originals),
        "choose definitions for GJ inspection",
    )
    files = {
        "cli": opt.cli,
        "dump": opt.dump,
        "acgjm": opt.acgjm,
        "catalog": CAT,
        "mincho": MINCHO,
        "gothic": GOTHIC,
    }
    if is_family:
        files.update(ipamj=opt.ipamj, patches=PATCHES)
    if opt.originals:
        files.update(repertoire=opt.originals)
    hashes = {k: file_hash(v) for k, v in files.items()}
    opt.out.mkdir(parents=True)
    (opt.out / "inputs.json").write_text(json.dumps(hashes, indent=2) + "\n")
    inputs = ["--dump", opt.dump, "--acgjm", opt.acgjm, "--ai-catalog", CAT]
    (family if is_family else definitions)(opt, inputs)
    require(
        all(file_hash(v) == hashes[k] for k, v in files.items()),
        "input files changed during run",
    )
    print("Verified", opt.task, opt.out)


if __name__ == "__main__":
    main()

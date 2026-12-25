"""Compile a three-face variable OTC or repeat the full Pan-CJK search.

Use the unmodified v0.10.0 Pan-CJK collection for the same style. Alternatively,
supply the matching layout directory and editable source.bgv and mid.keep
for each member for the ordinary build.
--search also reconstructs the masters. --qa runs the exhaustive checks.
"""

import argparse
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from arc_build import (
    COUNTS,
    GROUPS,
    LIMIT,
    PEAK,
    SOURCE,
    VERSION,
    build,
    check_reference,
)
from fit_roster import require
from pan_plan import digest, read, store

LAB = Path(__file__).resolve().parent
EDITABLE = ("source.bgv", "mid.keep")
BASE = ("compact_sfnt",)
QA = ("arc_sweep", "compact_audit", "compact_eval", "arc_screen", "arc_counters")
OTHER_QA = ("arc_variants",)
FULL = (
    "arc_make",
    "arc_polish",
    "arc_mix",
    "arc_guard",
    "arc_order",
    "arc_sweep",
    "compact_audit",
    "arc_compare",
)


def run(*args):
    print(">", *args, flush=True)
    subprocess.run([str(x) for x in args], check=True)


def compile_tools(dest, names):
    dest.mkdir(parents=True, exist_ok=True)
    flags = []
    for name in dict.fromkeys(names):
        if name != "compact_sfnt" and not flags:
            flags = shlex.split(
                subprocess.check_output(["pkg-config", "--cflags", "--libs", "freetype2"], text=True)
            )
        source = LAB / (name + ".cc")
        run(
            os.environ.get("CXX", "g++"),
            "-std=c++17",
            "-fopenmp",
            "-O3",
            "-ffp-contract=off",
            "-Wall",
            "-Wextra",
            "-Werror",
            source,
            *(flags if name != "compact_sfnt" else []),
            "-o",
            dest / name,
        )


def fingerprints(master):
    return {key: digest(master / key) for key in EDITABLE}


def assemble(folder, tools, style, old, masters, output=None):
    paths = folder / "masters"
    hashes = {}
    for group in GROUPS:
        src = masters / group
        dest = paths / group
        dest.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            for key in EDITABLE:
                shutil.copyfile(src / key, dest / key)
        hashes[group] = fingerprints(dest)
        run(tools / "compact_sfnt", dest / "source.bgv", dest, PEAK[style], 0, dest / "mid.keep")
    file = build(old, style, paths, output if output is not None else folder / "fonts")
    require(file.stat().st_size <= LIMIT, "OTC exceeds 128,000,000 bytes")
    manifest = dict(style=style, version=VERSION, source=SOURCE[style], files=hashes, sha256=digest(file))
    store(paths / "build.json", manifest)
    return file


def audit(folder, tools, style, old, groups, ots, resume):
    # Keep Python FreeType and HarfBuzz optional for editable-source builds.
    import arc_examples
    import arc_gj
    import arc_holdout
    import freetype as ft
    from arc_counter_report import THRESHOLDS, sensitivity
    from arc_layout import verify
    from arc_review import MARGIN, SIZES, STEPS, WEIGHTS, review
    from arc_screen_report import report as screen_report

    file = folder / "fonts" / f"Bunsen{style}-PanCJK-Compact-VF.otc"
    sha = digest(file)
    masters = folder / "masters"
    build_info = read(masters / "build.json")
    require(
        build_info["sha256"] == sha and build_info["source"] == digest(old) == SOURCE[style],
        "build changed",
    )
    qa = folder / "qa"
    qa.mkdir(parents=True, exist_ok=True)
    if not (resume and (qa / "layout.json").exists() and read(qa / "layout.json")["sha256"] == sha):
        verify(file, old, style, ots, qa / "layout.json")
    if "MJ" in groups:
        import arc_variants

        target = qa / "variants.json"
        saved = read(target) if resume and target.exists() else {}
        if (
            saved.get("sha256") != sha
            or saved.get("source") != SOURCE[style]
            or saved.get("freetype") != arc_variants.freetype_version(tools)
            or saved.get("tool") != digest(tools / "arc_variants")
            or saved.get("recipe") != digest(Path(arc_variants.__file__))
        ):
            arc_variants.study(style, file, qa, tools, old)
    for g in groups:
        idx = GROUPS.index(g)
        d = masters / g
        source = fingerprints(d)
        require(source == build_info["files"][g], "master file changed")
        mark = qa / f"{g}-checks.json"
        summary = dict(
            face=idx,
            sha256=sha,
            source=SOURCE[style],
            step=1,
            geometry_step=1,
            margin=MARGIN,
            samples=COUNTS[idx] * STEPS,
            masters=source,
            weights=list(WEIGHTS),
            sizes=list(SIZES),
        )
        levels = THRESHOLDS if g == "GJ" else [128]
        summary["thresholds"] = list(levels)
        if g == "GJ":
            summary.update(gj_sizes=list(arc_gj.SIZES), gj_range=[arc_gj.AXIS[0], arc_gj.AXIS[-1]])
        summary.update(holdout_sizes=list(arc_holdout.SIZES), holdout_weights=list(arc_holdout.WEIGHTS))
        # Track partial faces too. The complete marker is written only
        # after every output exists, and the reports re-hash the data.
        summary.update(engine=list(ft.version()), tools={name: digest(tools / name) for name in QA})
        partial = qa / f"{g}-progress.json"
        previous = {}
        if resume:
            for prior in (mark, partial):
                if not prior.exists():
                    continue
                record = read(prior)
                if all(record.get(k) == v for k, v in summary.items()):
                    previous = record.get("files", {})
                    break
        mark.unlink(missing_ok=True)
        verified = {}

        def check(paths, program, *args):
            if not all(p.is_file() and previous.get(p.name) == digest(p) for p in paths):
                run(tools / program, *args)
            else:
                print("verified", paths[0].name, flush=True)
            verified.update({p.name: digest(p) for p in paths})
            store(partial, dict(summary, files=verified))

        scan = qa / f"{g}-sweep.tsv"
        axis = qa / f"{g}-axis.tsv"
        check([scan], "arc_sweep", d / "source.bgv", d / "mid.keep", scan, MARGIN)
        check([axis, axis.with_suffix(".tsv.pairs")], "compact_audit", file, idx, 1, 1, axis)
        for prefix, sizes, weights in [
            ("", SIZES, WEIGHTS),
            ("fractional-", arc_holdout.SIZES, arc_holdout.WEIGHTS),
        ]:
            for px in sizes:
                data = qa / f"{g}-{prefix}{px}.bin"
                check([data], "compact_eval", file, old, "--pair-only", idx, px, 0, data, *weights)
        if g == "GJ":
            for px in arc_gj.SIZES:
                data = qa / f"GJ-axis-{px}.bin"
                check([data], "compact_eval", file, old, "--pair-only", idx, px, 0, data, *arc_gj.AXIS)
        screen = qa / f"{g}-screen.bin"
        check([screen], "arc_screen", file, idx, screen, *WEIGHTS)
        for level in levels:
            count = qa / f"{g}-counters-{level}.tsv"
            check([count], "arc_counters", file, idx, 400, level, count)
        partial.replace(mark)
    if all((qa / f"{g}-checks.json").exists() for g in GROUPS):
        review(folder, style, old)
        screen_report(folder, style)
        sensitivity(qa, style)
        arc_holdout.fractional(qa, style)
        arc_gj.report(folder, style, old)
        arc_examples.report(folder, style)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("style", choices=SOURCE)
    parser.add_argument(
        "old", type=Path, help="v0.10.0 Pan-CJK variable OTC or directory with the three .layout files"
    )
    parser.add_argument("folder", type=Path, help="Working directory for this family")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--masters", type=Path, help="Folder with MJ, GJ and EX subdirectories")
    src.add_argument(
        "--search", action="store_true", help="Regenerate all candidates and choose the masters"
    )
    src.add_argument("--check-only", action="store_true", help="Test an existing build")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument(
        "--batch",
        type=int,
        default=12000,
        help="GIDs per checkpoint for --search --resume. Zero to disable.",
    )
    parser.add_argument("--qa", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Reuse complete matching face reports")
    parser.add_argument(
        "--groups", nargs="+", choices=GROUPS, default=GROUPS, help="Limit QA to specified faces"
    )
    parser.add_argument("--ots", default="ots-sanitize")
    parser.add_argument("--tools", type=Path, help="Use already compiled tools")
    args = parser.parse_args()
    style, old, folder = args.style, args.old.resolve(), args.folder.resolve()
    check_reference(old, style)
    if old.is_dir():
        require(args.masters and not args.qa, "--search and --qa require the v0.10.0 OTC")
    require(args.jobs > 0 and args.batch >= 0, "invalid jobs or batch size")
    os.environ["OMP_NUM_THREADS"] = str(args.jobs)
    folder.mkdir(parents=True, exist_ok=True)
    qa = args.qa or args.check_only
    tools = args.tools.resolve() if args.tools else folder / "bin"
    if not args.tools:
        compile_tools(tools, BASE + (FULL if args.search else ()) + (QA + OTHER_QA if qa else ()))
    if args.search:
        from arc_search import search

        search(style, old, folder, tools, args.resume, args.batch)
    elif args.masters:
        assemble(folder, tools, style, old, args.masters)
    if qa:
        audit(folder, tools, style, old, args.groups, args.ots, args.resume)


if __name__ == "__main__":
    main()

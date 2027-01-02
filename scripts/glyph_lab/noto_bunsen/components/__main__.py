"""Read, deconstruct and assemble components. Work only in new directories."""

import argparse
from pathlib import Path

import cv2


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for command, description in (
        ("gj-refine", "re-read GJ proposals at four sizes and test mark repairs"),
        ("gj-match", "look for top/bottom or left/right components in Noto Serif CJK"),
        (
            "gj-compose",
            "reassemble GJ proposals and check against all 9,420 reference drawings",
        ),
    ):
        g = sub.add_parser(command, help=description)
        g.add_argument("font", type=Path, help="Noto Serif CJK Regular 2.003 TTC")
        g.add_argument(
            "reference", type=Path, help="acgjm.ttf 20260818, for recognition"
        )
        if command == "gj-refine":
            g.add_argument("proof", type=Path, help="gj-compose folder")
            g.add_argument(
                "--refit",
                action="store_true",
                help="retry local placement of rejected pairs",
            )
            g.add_argument("--jobs", type=int, default=1)
        if command == "gj-compose":
            g.add_argument("readings", type=Path, help="gj-match folder")
            g.add_argument(
                "--list",
                dest="selection",
                type=Path,
                help="GJ numbers in a figure or 番号 column",
            )
            g.add_argument("--jobs", type=int, default=1)
        g.add_argument("dest", type=Path)
    review = sub.add_parser(
        "gj-review", help="Offline GJ proof and decision sheet for a Civic build"
    )
    for item in ("reference", "initial", "proof", "package", "dest"):
        review.add_argument(item, type=Path)
    review.add_argument("--decisions", type=Path, required=True)
    review.add_argument(
        "--zip", action="store_true", help="also archive the offline review folder"
    )
    review.add_argument(
        "--groups", type=int, default=4, help="number of review assignments"
    )
    merge = sub.add_parser(
        "gj-merge", help="merge GJ review sheets relative to a common base"
    )
    for item in ("reference", "proof", "base", "dest"):
        merge.add_argument(item, type=Path)
    merge.add_argument("sheets", type=Path, nargs="+")
    merge.add_argument(
        "--assignments",
        type=Path,
        help="require the matching gj-review folder and part names",
    )
    r = sub.add_parser(
        "recognize",
        help="read a binary left/right structure without looking at identities",
    )
    r.add_argument("font", type=Path)
    r.add_argument("dest", type=Path)
    r.add_argument("--member", type=int, default=0)
    r.add_argument("--weight", type=int, default=400)
    r.add_argument(
        "--registry",
        type=Path,
        help="MJ/GJ registry from mincho.coverage. Omit to scan all local slots",
    )
    r.add_argument(
        "--list",
        dest="selection",
        type=Path,
        help="restrict evaluation to the MJ numbers in a review TSV",
    )
    d = sub.add_parser(
        "deconstruct", help="extract reusable contours and verify restoration"
    )
    d.add_argument("font", type=Path)
    d.add_argument("readings", type=Path)
    d.add_argument("dest", type=Path)
    c = sub.add_parser(
        "assemble", help="make an OFL component proof from structure and parts"
    )
    c.add_argument("base", type=Path, help="deconstructed Bunsen OFL library")
    c.add_argument("donors", type=Path, help="deconstructed Noto Serif CJK library")
    c.add_argument("dest", type=Path)
    c.add_argument(
        "--target", type=Path, help="structures.jsonl (omit to reassemble unchanged)"
    )
    c.add_argument(
        "--list", dest="selection", type=Path, help="restrict to a list of MJ numbers"
    )
    c.add_argument(
        "--verify", type=Path, help="independently compare to this completed OFL OTC"
    )
    c.add_argument(
        "--strict",
        action="store_true",
        help="report holds or failed verification with exit 1",
    )
    i = sub.add_parser(
        "identify", help="propose names for right sides; keep close calls on hold"
    )
    i.add_argument("font", type=Path)
    i.add_argument("readings", type=Path)
    i.add_argument("dest", type=Path)
    i.add_argument(
        "--library", type=Path, help="prefer exact isolated OFL contours when available"
    )
    i.add_argument(
        "--matcher",
        choices=("profile", "angular", "soft"),
        default="profile",
        help="angular/soft use directional bins and regional templates; soft adds bilinear cell pooling",
    )
    h = sub.add_parser(
        "harvest",
        help="find intact source parts, excluding the targets in all five regional faces",
    )
    h.add_argument("font", type=Path)
    h.add_argument("registry", type=Path)
    h.add_argument("target", type=Path, help="named trees, e.g. suggested.jsonl")
    h.add_argument("dest", type=Path)
    h.add_argument(
        "--list", dest="selection", type=Path, help="restrict to these MJ numbers"
    )
    h.add_argument(
        "--matcher",
        choices=("profile", "angular", "soft"),
        default="profile",
        help="angular/soft rank alternate right-side templates without reintroducing excluded slots",
    )
    a = sub.add_parser("compose", help="compose a proof using only other ideographs")
    a.add_argument("font", type=Path)
    a.add_argument("registry", type=Path)
    a.add_argument("bank", type=Path, help="harvest output folder")
    a.add_argument("dest", type=Path)
    a.add_argument(
        "--verify", type=Path, help="compare after composition with a completed OTC"
    )
    a.add_argument(
        "--checklist",
        action="store_true",
        help="only propose results passing all registered figure probes",
    )
    a.add_argument(
        "--strict", action="store_true", help="exit 1 on any withheld assembly"
    )
    e = sub.add_parser(
        "explain",
        help="review withheld compositions, reference cuts and original donors offline",
    )
    e.add_argument("font", type=Path, help="Noto Serif CJK Regular TTC")
    e.add_argument("registry", type=Path)
    e.add_argument("bank", type=Path, help="harvest folder")
    e.add_argument("proof", type=Path, help="compose folder")
    e.add_argument("reference", type=Path, help="IPAmj, raster comparison only")
    e.add_argument("readings", type=Path, help="identify folder for the reference")
    e.add_argument("actual", type=Path, help="completed Bunsen OFL Regular OTC")
    e.add_argument("dest", type=Path)
    e.add_argument("--first", type=Path, help="first compose attempt on the same bank")
    e.add_argument("--site", type=Path, help="inspection site for the completed OTC")
    b = sub.add_parser(
        "benchmark",
        help="score repeated left-side cuts and alternate right templates against IDS",
    )
    b.add_argument("font", type=Path)
    b.add_argument("ids", type=Path)
    b.add_argument("dest", type=Path)
    b.add_argument(
        "--groups",
        default="扌女訁釒",
        help="evaluation only; use 木亻口氵 for development",
    )
    b.add_argument(
        "--soft",
        action="store_true",
        help="use exact-integer bilinear spatial binning in orientation.Index",
    )
    b.add_argument(
        "--prefer-unified",
        action="store_true",
        help="prefer Unified CJK Ideographs over Compatibility Ideographs Supplement for alternate GIDs",
    )
    t = sub.add_parser(
        "trial", help="measure directional features independently of segmentation"
    )
    t.add_argument("font", type=Path)
    t.add_argument("ids", type=Path)
    t.add_argument("dest", type=Path)
    t.add_argument(
        "--groups",
        default="木亻口氵",
        help="left children to select for evaluation only",
    )
    q = sub.add_parser(
        "compare", help="find structural differences at aligned MJ numbers"
    )
    q.add_argument("reference", type=Path)
    q.add_argument("specimen", type=Path)
    q.add_argument("dest", type=Path)
    q.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 if any reading differs or none match",
    )
    demo = sub.add_parser(
        "demo",
        help="show the reading, extracted parts and reassembled outlines offline",
    )
    demo.add_argument("base", type=Path)
    demo.add_argument("donors", type=Path)
    demo.add_argument("proof", type=Path, help="completed assembly report")
    demo.add_argument("reference", type=Path, help="IPAmj font, rendered only")
    demo.add_argument("dest", type=Path)
    demo.add_argument(
        "--actual", type=Path, help="completed Regular OTC for independent comparison"
    )
    demo.add_argument("--site", type=Path, help="inspection site for --actual")
    ext = sub.add_parser(
        "gj-match-ext",
        help="extended GJ discovery with soft binning, standalone Noto, 3-part splits, and vector hints",
    )
    ext.add_argument("font", type=Path, help="Noto Serif CJK Regular 2.003 TTC")
    ext.add_argument("reference", type=Path, help="acgjm.ttf 20260818, for recognition")
    ext.add_argument("dest", type=Path)
    ext.add_argument("--soft", action="store_true", help="use soft bilinear 8x8 binning")
    ext.add_argument(
        "--standalone", action="store_true", help="fallback to standalone Noto glyphs"
    )
    ext.add_argument(
        "--three-part",
        action="store_true",
        help="1-level recursive 3-part matching on one-sided cuts",
    )
    ext.add_argument(
        "--vector-hints",
        action="store_true",
        help="discover disjoint reference contour groups (including ⿸/⿺) on raster-unsplit glyphs",
    )
    ext.add_argument(
        "--projection",
        type=Path,
        default=None,
        help="optional Stage-1 cross-font Ridge projection (.npz)",
    )
    ext.add_argument(
        "--limit",
        type=int,
        default=None,
        help="max side distance (defaults to 17,300 with --soft, else 32,000)",
    )
    ext_c = sub.add_parser(
        "gj-compose-ext",
        help="compose and audit Step C rescued_standalone GJ proposals via regional.piece()",
    )
    ext_c.add_argument("font", type=Path, help="Noto Serif CJK Regular 2.003 TTC")
    ext_c.add_argument("reference", type=Path, help="acgjm.ttf 20260818, for recognition")
    ext_c.add_argument("readings", type=Path, help="gj-match-ext folder")
    ext_c.add_argument("dest", type=Path)
    ext_c.add_argument("--jobs", type=int, default=1)
    ext_c.add_argument("--limit-count", type=int, default=0, help="optional cap for smoke runs")
    fp = sub.add_parser(
        "fit-projection",
        help="fit a deterministic IPAmj -> Noto Serif CJK 512D Ridge projection (.npz)",
    )
    fp.add_argument("font", type=Path, help="Noto Serif CJK Regular 2.003 TTC")
    fp.add_argument("source", type=Path, help="IPAmj Mincho TTF")
    fp.add_argument("dest", type=Path, help="output .npz projection path")
    fp.add_argument("--soft", action="store_true")
    fp.add_argument("--alpha", type=float, default=0.1)
    fp.add_argument("--max-train", type=int, default=4000)
    a = p.parse_args(argv)
    if a.action == "demo" and a.site and not a.actual:
        p.error("--site requires --actual")
    if a.action == "recognize" and a.selection and not a.registry:
        p.error("--list requires --registry")
    return a


def main(argv=None):
    cv2.setNumThreads(1)
    args = arguments(argv)
    if args.action == "gj-match":
        from .gj_match import run

        run(args)
    elif args.action == "gj-match-ext":
        from .pairing_ext import run_cli

        run_cli(args)
    elif args.action == "gj-compose-ext":
        from .gj_compose_ext import run_cli

        run_cli(args)
    elif args.action == "fit-projection":
        from .crossfont import fit_cli

        fit_cli(args)
    elif args.action == "gj-merge":
        from .gj_team import run

        run(args)
    elif args.action == "gj-review":
        from .gj_review import run

        run(args)
    elif args.action == "gj-refine":
        from .gj_refine import run

        run(args)
    elif args.action == "gj-compose":
        from .gj_compose import run

        run(args)
    elif args.action == "recognize":
        from .reader import recognize

        recognize(args)
    elif args.action == "deconstruct":
        from .library import deconstruct

        deconstruct(args)
    elif args.action == "assemble":
        from .proof import assemble

        return assemble(args)
    elif args.action == "identify":
        from .identify import identify

        identify(args)
    elif args.action == "harvest":
        from .harvest import harvest

        harvest(args)
    elif args.action == "compose":
        from .compose import compose

        return compose(args)
    elif args.action == "explain":
        from .explain import publish

        publish(args)
    elif args.action == "benchmark":
        from .benchmark import run

        run(args)
    elif args.action == "trial":
        from .trial import run

        run(args)
    elif args.action == "compare":
        from .audit import compare

        return compare(args)
    elif args.action == "demo":
        from .demo import publish

        publish(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

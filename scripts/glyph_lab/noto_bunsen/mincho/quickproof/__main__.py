"""Proof changes by MJ/GJ number. Use a full build for release certification."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

import cv2
from noto_parts import check, sha

from ... import figure_checks, supplements
from . import run, scope, sheet


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path, help="previous Regular 400 OFL OTC")
    p.add_argument(
        "registry", type=Path, help="character registry TSV from mincho.coverage"
    )
    p.add_argument("ipa", type=Path, help="IPAmj 006.01 TTF, reference only")
    p.add_argument("dest", type=Path, help="new local proof directory")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--inputs", type=Path, help="draft from the pinned OFL source directory"
    )
    source.add_argument(
        "--after", type=Path, help="compare both core faces with this finished OTC"
    )
    p.add_argument(
        "--verify", type=Path, help="compare a draft against a completed OTC"
    )
    p.add_argument(
        "--component",
        action="append",
        default=[],
        help="exact checklist component, repeatable",
    )
    p.add_argument(
        "--figure",
        action="append",
        default=[],
        help="exact figure, e.g. MJ006373, repeatable",
    )
    p.add_argument(
        "--list",
        dest="selection",
        type=Path,
        help="TSV with figure or 番号 column. Uses IDs only",
    )
    p.add_argument(
        "--module",
        action="append",
        default=[],
        help="also draft ALL outputs of this drawing module, repeatable",
    )
    p.add_argument(
        "--index",
        type=Path,
        help="DATA/drawings.tsv from an earlier build (auto-detected if present)",
    )
    p.add_argument(
        "--admin", type=Path, help="pinned acgjm.ttf for comparisons including GJ"
    )
    p.add_argument(
        "--site",
        type=Path,
        help="local inspection site for the finished or verified OTC",
    )
    p.add_argument(
        "--show-all",
        action="store_true",
        help="include unchanged control figures in HTML",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 after writing results for unresolved measures, unscheduled changes or unmapped edits",
    )
    a = p.parse_args(argv)
    if a.selection:
        a.figure.extend(scope.figure_list(a.selection))
    if a.after and (a.module or a.verify or a.index):
        p.error("--module, --verify and --index apply only to --inputs")
    if a.inputs and not (a.component or a.figure or a.module):
        p.error("--inputs needs a component, figure or module")
    if a.inputs and not a.index:
        path = a.before.parent / "DATA" / "drawings.tsv"
        if path.is_file():
            a.index = path
    if a.inputs and not a.admin:
        a.admin = a.inputs / supplements.ADMIN
    if a.site and not (a.after or a.verify):
        p.error("--site requires a verified or complete OTC")
    return a


def inspect(args):
    args.dest.parent.mkdir(exist_ok=True, parents=True)
    check(not args.dest.exists(), "Choose a new proof directory")
    report = {
        "mode": "draft" if args.inputs else "otc",
        "components": sorted(set(args.component)),
        "modules": sorted(set(args.module)),
        "figures": sorted(set(args.figure)),
        "sha256": {
            key: sha(path)
            for key in (
                "before",
                "after",
                "verify",
                "ipa",
                "registry",
                "index",
                "admin",
                "selection",
            )
            if (path := getattr(args, key))
        },
    }
    report["sha256"]["checklist"] = sha(figure_checks.TABLE)
    if args.inputs:
        from .. import regional, sources

        folder = Path(sources.__file__).parent
        tables = {name: sha(folder / name) for name in sorted(sources.TABLES)}
        report["recipe_tables"] = tables
        report["drawing_code"] = {
            path.name: sha(path) for path in sorted(folder.glob("*.py"))
        }
        report["unsealed_tables"] = [
            k for k, v in tables.items() if v != sources.TABLES[k]
        ]
        report["font_inputs"] = {
            name: sha(args.inputs / name)
            for name in (
                sources.LATIN,
                sources.CJK,
                regional.EARLIER_FILE,
                *sources.EXTRA,
            )
        }
    if args.site:
        site = args.site / "index.html"
        data = json.loads(
            (args.site / "data" / "summary.json").read_text(encoding="utf8")
        )
        digest = report["sha256"].get("after") or report["sha256"]["verify"]
        check(
            site.is_file() and data["proof"] == digest,
            "Inspection site is for a different OTC",
        )
        report["site"] = quote(os.path.relpath(site.resolve(), args.dest.resolve()))
    with TemporaryDirectory(dir=args.dest.parent) as tmp:
        out = Path(tmp) / "proof"
        out.mkdir()
        run.process(args, out, report, sheet.render_sheet)
        report["files"] = {p.name: sha(p) for p in sorted(out.iterdir())}
        (out / "summary.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf8",
        )
        check(not args.dest.exists(), "Another process created the proof directory")
        out.rename(args.dest)
    return report


def needs_review(report):
    return bool(
        report["unmapped"]
        or report.get("not_rebuilt")
        or any(report["queues"].get(k) for k in ("spill", "inspect"))
    )


def main(argv=None):
    cv2.setNumThreads(1)
    args = arguments(argv)
    report = inspect(args)
    print(
        "Compared",
        report["compared"],
        "changed",
        report["changed"],
        "priorities",
        report["queues"],
        "unmapped",
        report["unmapped"],
    )
    print("Local proof", args.dest / "index.html")
    return int(args.strict and needs_review(report))


if __name__ == "__main__":
    raise SystemExit(main())

"""Compare published inputs, aliases and GJ IDs only. Never imported by the builder."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from fontTools.ttLib import TTFont
from noto_parts import check, sha

from .repertoire import FACES, equivalent, fingerprint, mapping

RC_SHA = "09a5b2a3504ad04b88c982c9fa02e5aaddc0947a003c2add164a4457220a0607"
GO_SHA = "8920f6ad263b7afec1df3034342bccf57f853f7fbffb20a355b1b3b7a702637a"


def rows(path):
    with path.open(encoding="utf8", newline="") as f:
        yield from csv.DictReader(f, delimiter="\t")


def compare(reference, study, style, *, append_only=False):
    result = {
        "published": reference.name,
        "study": study.name,
        "published_sha256": sha(reference),
        "study_sha256": sha(study),
    }
    combined = set()
    for index, face in enumerate(FACES):
        with (
            TTFont(reference, fontNumber=index, lazy=True) as source,
            TTFont(study, fontNumber=index, lazy=True) as actual,
        ):
            expected = mapping(source)
            keys = mapping(actual)
            if append_only and not index:
                equivalent(expected, {k: n for k, n in keys.items() if k in expected})
            else:
                equivalent(expected, keys)
            combined.update(keys)
            count = len(actual.getBestCmap())
            result[face] = {
                "scalars": count,
                "variations": len(keys) - count,
                "missing": 0,
                "extra": len(keys.keys() - expected.keys()),
                "changed_aliases": 0,
                "alias_sha256": fingerprint(keys),
            }
            if index:
                names = {
                    r["gj_name"]: r["sequences"]
                    for r in rows(reference.parent / "GJ/sources.tsv")
                    if r["gj_name"]
                }
                observed = {
                    r["source"]: r["keys"]
                    for r in rows(study.parent / f"DATA/{style}.tsv")
                    if r["face"] == "GJ" and r["method"].startswith("gj-")
                }
                check(
                    len(names) == 9420 and names == observed,
                    "Published GJ numbers do not match",
                )
                result["administrative_ids"] = len(names)
    result["distinct_scalars"] = sum(len(k) == 1 for k in combined)
    result["distinct_variations"] = sum(len(k) == 2 for k in combined)
    return result, combined


def run(rc, gothic, folder):
    check(sha(rc) == RC_SHA, "Expected Bunsen Mincho 1.0.0-rc.1")
    check(sha(gothic) == GO_SHA, "Expected Bunsen Gothic 0.25.0-preview.2")
    result = {}
    for style, source in (("Sans", gothic), ("Serif", rc)):
        result[style], observed = compare(
            source, folder / f"BunsenStudy{style}-Regular.otc", style
        )
        if style == "Sans":
            combined = observed
        else:
            check(combined == observed, "Different combined repertoires")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rc", type=Path)
    p.add_argument("gothic", type=Path)
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    print(json.dumps(run(a.rc, a.gothic, a.folder), indent=2))

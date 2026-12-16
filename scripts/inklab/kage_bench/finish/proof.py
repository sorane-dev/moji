"""Summarize native, post-TTF and post-CFF results, only after exact readback.

The input is the output of terminal_proof.py family in feat/kage-proof.
This file publishes aggregates and hashes. No fonts, bitmaps, raw contours,
archives, host paths or account identifiers are needed in the summary.
"""

from argparse import ArgumentParser
from pathlib import Path

from sources import hash_of

from .volume import VARIANTS, check, read, store

PROOFS = {
    "proof": tuple(VARIANTS),
    "exact": ("book",),
    "family": ("book", "book-light", "book-medium"),
    "joint": ("book-combined", "book-combined-light", "book-combined-medium"),
    "fixed": ("book-fixed",),
    "frame": ("book-frame", "wide-frame"),
    "frame-fixed": ("book-frame-fixed",),
    "combined": (
        "book-combined",
        "wide-combined",
        "book-combined-light",
        "book-combined-medium",
    ),
}
BASES = {
    "book-light": "light",
    "book-medium": "medium",
    "book-combined-light": "light",
    "book-combined-medium": "medium",
}
LANES = ("", "-ttf", "-otf")


def stats(folder):
    it = read(folder / "quality_summary.json")
    data = it["overall_all"]
    ivs = it["ivs_summary"]
    return {
        "evaluated": data["count"],
        "valid": data["clean_count"],
        "topology": data["topo_error_glyphs"],
        "t_gaps": data["t_junction_gap_glyphs"],
        "ai_gj_topology": it["acgjm_ai"]["topo_error_glyphs"],
        "iou": [data["mean_iou_" + str(px)] for px in [128, 48, 24, 16]],
        "ink": data["mincho_mean_ink"],
        "counter24": data["mincho_counter_24_retention"],
        "pairs": ivs["pair_count"],
        "bases": ivs["base_codepoints_evaluated"],
        "confused": ivs["mincho_confused_count"],
        "collapsed": ivs["mincho_collapsed_count"],
    }


def policy(root, label, key):
    folder = root / "plans" / label
    plan = read(folder / (key + "-check.json"))
    check(
        plan["sha256"] == hash_of(folder / (key + ".json")) and plan["verified"],
        "unverified plan",
    )
    trials = []
    audit = root / "audit"
    base = BASES.get(key, "current")
    for lane, a in zip(LANES, plan["audits"], strict=True):
        summaries = []
        stack = [("next", base), ("next", key), (label, key)]
        for (version, run), verified in zip(stack, a["measurements"], strict=True):
            directory = audit / (version + lane) / run
            digests = read(directory / "quality_drawing.json")["compiled"]
            summary = stats(directory)
            check(digests == verified["compiled"], "unmatched fonts")
            for field, k in [
                ("valid", "valid"),
                ("topology", "with_regions"),
                ("pairs", "pairs"),
                ("confused", "mincho_confused"),
                ("collapsed", "mincho_collapsed"),
            ]:
                check(summary[field] == verified[k], "unexpected " + field)
            check(
                all(
                    abs(x - y) < 1e-9
                    for x, y in zip(summary["iou"], verified["iou"], strict=True)
                ),
                "wrong audit",
            )
            summaries.append(summary)
        trials.append(summaries)
    out = {
        k: plan[k]
        for k in (
            "sha256",
            "strict",
            "optical",
            "accepted",
            "excluded",
            "candidates",
            "families",
            "reasons",
        )
    }
    out["results"] = dict(zip(("engine", "ttf", "otf"), trials, strict=True))
    item = root / "plans" / "auxiliary" / (key + ".json")
    out["extra_vetoes"] = len(read(item)["names"])
    final = folder / "grids" / (key + ".json")
    grid = read(final)
    check(
        not grid["names"] and all(not v["added"] for v in grid["checks"]),
        "unresolved FreeType warnings",
    )
    check(
        grid["files"]
        == [
            s["measurements"][i]["compiled"]["gj"]
            for i in (0, 2)
            for s in plan["audits"][1:]
        ],
        "stale independent prints",
    )
    out["freetype"] = grid["freetype"]
    out["grids"] = grid["checks"]
    return out


def report(root, policies):
    results = {}
    for label in policies:
        for key in PROOFS[label]:
            results[label + "/" + key] = policy(root, label, key)
    return {
        "samples": "Rows are [original at this weight, all local changes, selected changes]. IoU order 128 48 24 16. Counts are warning glyphs or IVS pairs.",
        "data": results,
    }


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("policies", nargs="+", choices=list(PROOFS))
    args = p.parse_args()
    store(args.out, report(args.directory, args.policies))

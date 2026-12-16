"""Test one proposed KAGE reference substitution with the existing CLI.

A proposal applies to a *single* line of a draft. A substitution profile
applies to every matching reference, including nested ones. Keep those two
operations distinct. The profile generated here has an empty default. Only
the inspection and second audit activate the hypothesis.

Example:
    python scripts/review_part.py --refs u5203-02 u5203-g02 --out work/part-test \
        --cli target/release/moji-kage --dump "$DUMP" --ipamj "$IPAMJ" --acgjm "$ACGJM"
"""

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLAGS = ("mincho_confused", "mincho_collapsed", "gothic_collapsed")
WARNINGS = (
    "topo_error_glyphs",
    "missing_marks_total",
    "new_counters_total",
    "opened_counters_total",
    "declared_t_gap_total",
    "gothic_declared_t_gap_total",
)
REFERENCE = re.compile(r"([a-zA-Z0-9_][a-zA-Z0-9_.-]*)(?:@([1-9][0-9]*))?")


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def parse(key):
    match = REFERENCE.fullmatch(key)
    require(match and len(key) <= 256, "invalid glyph reference")
    version = int(match[2]) if match[2] else None
    require(version is None or version <= 4294967295, "version outside the KAGE range")
    return match[1], version


def profile(source, target):
    stem, v = parse(source)
    parse(target)
    require(source != target, "same reference")
    selector = {"kind": "latest_only"} if v is None else {"kind": "exact", "version": v}
    rule = {"source": stem, "target": target, "selector": selector}
    return {
        "schema_version": 1,
        "default_profile": "default",
        "custom_parts": {},
        "profiles": {
            "default": {"rules": []},
            "what-if": {
                "description": "Local trial, never enable for publication",
                "rules": [rule],
            },
        },
    }


def draft_pair(before, after):
    """A box change stays local. Never infer a multi-part or stretch edit."""

    def strokes(kage):
        require(isinstance(kage, str) and kage.strip(), "missing KAGE")
        return [s.strip().split(":") for s in kage.strip().split("$")]

    old, new = strokes(before), strokes(after)
    require(len(old) == len(new), "stroke count changed")
    diff = [i for i, (x, y) in enumerate(zip(old, new, strict=True)) if x != y]
    require(len(diff) == 1, "compare a single changed reference")
    i = diff[0]
    a, b = old[i], new[i]
    require(
        len(a) >= 8 and len(a) == len(b) and a[0] == b[0] == "99",
        "expected a KAGE 99 reference",
    )
    require(a[1:3] == b[1:3] and a[8:] == b[8:], "stretch or transform changed")
    parse(a[7])
    parse(b[7])
    require(a[7] != b[7], "no reference changed")
    boxes = [[int(s) for s in row[3:7]] for row in (a, b)]
    return (a[7], b[7]), {
        "line": i + 1,
        "before": boxes[0],
        "after": boxes[1],
        "frameChanged": boxes[0] != boxes[1],
    }


def proposal(note, dump_sha):
    require(
        note.get("kind") == "moji-part-review-v1" and note["review_only"] is True,
        "expected a review draft",
    )
    require(note["dump"] == dump_sha, "different dictionary snapshot")
    return draft_pair(note["before"], note["after"])


def bool_field(row, k):
    flag = row[k]
    require(flag in ("false", "true"), f"bad {k}")
    return flag == "true"


def pairs(path):
    result = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            key = (row["base"], row["var_a"], row["var_b"])
            require(key not in result, "duplicate IVS pair")
            margin = float(row["min_margin"])
            require(math.isfinite(margin), "nonfinite margin")
            result[key] = {
                "names": [row[u] for u in ("kage_a", "kage_b")],
                "gids": [int(row[u]) for u in ("gid_a", "gid_b")],
                "reference": row["ref_pair_iou"],
                "margin": margin,
                "flags": [k for k in FLAGS if bool_field(row, k)],
                "mincho": float(row["mincho_pair_iou"]),
                "gothic": float(row["gothic_pair_iou"]),
            }
    return result


def compare(old, new, names):
    require(old.keys() == new.keys() and old, "different IVS inventory")
    changed = []
    stats = Counter()
    for key, a in sorted(old.items()):
        b = new[key]
        require(
            all(a[k] == b[k] for k in ("names", "gids", "reference")),
            "different identity or reference",
        )
        if not names.intersection(a["names"]):
            require(a == b, "unexpected change outside inspected parents")
            continue
        plus = sorted(set(b["flags"]) - set(a["flags"]))
        minus = sorted(set(a["flags"]) - set(b["flags"]))
        stats.update("added_" + s for s in plus)
        stats.update("removed_" + s for s in minus)
        x, y = a["margin"], b["margin"]
        stats["lower" if y < x else "higher" if y > x else "equal"] += 1
        changed.append(
            {
                "key": list(key),
                "parents": a["names"],
                "margin": [x, y],
                "added": plus,
                "removed": minus,
                "minchoOverlap": [a["mincho"], b["mincho"]],
                "gothicOverlap": [a["gothic"], b["gothic"]],
            }
        )
    return changed, dict(stats)


def inspected(info, source, target):
    require(
        not info["diagnostics"] and info["profile"] == "what-if",
        "invalid or incomplete profile",
    )
    names = {r["glyph_name"] for r in info["affected_glyphs"]}
    require(
        len(names) == len(info["affected_glyphs"]) == info["affected_glyph_count"],
        "need --all-affected",
    )
    hit = 0
    for item in info["affected_glyphs"]:
        require(item["events"], "missing events")
        for event in item["events"]:
            require(
                event["requested_ref"] == source
                and event["target_ref"] == target
                and event["target_resolved_key"] == target
                and event["source_resolved_key"] == source,
                "unexpected source, target or version fallback",
            )
            hit += 1
    require(hit == info["total_substitution_hits"], "incomplete event list")
    return names


def review(path, source, target, scope_only=False):
    data = read(path / "parents.json")
    names = inspected(data, source, target)
    result = {
        "review_only": True,
        "from": source,
        "to": target,
        "checked": data["total_glyphs_checked"],
        "hits": data["total_substitution_hits"],
        "parents": sorted(names),
        "inspected": digest(path / "parents.json"),
    }
    if scope_only or not names:
        return dict(result, verdict="scope-only" if names else "no-match")
    roots = [path / t for t in ("default", "what-if")]
    a, b = [read(r / "quality_summary.json") for r in roots]
    for k in ("total_queued", "total_evaluated", "ref_empty_count"):
        require(a[k] == b[k], "coverage differs")
    old, new = [pairs(r / "ivs_audit.tsv") for r in roots]
    counts = [s["ivs_summary"] for s in (a, b)]
    for sample, inventory in zip(counts, (old, new), strict=True):
        require(sample["pair_count"] == len(inventory), "wrong number of pairs")
        for flag in FLAGS:
            require(
                sample[flag + "_count"]
                == sum(flag in v["flags"] for v in inventory.values()),
                "different audit totals",
            )
    diffs, stats = compare(old, new, names)
    totals = {k: [s[k + "_count"] for s in counts] for k in FLAGS}
    valid = [s["overall_all"] for s in (a, b)]
    for k in ("clean_count", "gothic_clean_count"):
        require(valid[0][k] == valid[1][k], "validity changed")
    warnings = {k: [s[k] for s in valid] for k in WARNINGS}
    reasons = [k for k, (x, y) in warnings.items() if y > x]
    reasons.extend("added_" + k for k in FLAGS if stats.get("added_" + k))
    return dict(
        result,
        verdict="hold" if reasons else "manual-review",
        reasons=reasons,
        glyphs=valid[0]["clean_count"],
        mean128=[s["mean_iou_128"] for s in valid],
        warnings=warnings,
        ivs={"pairs": len(old), "totals": totals, "counts": stats, "affected": diffs},
    )


def request(args):
    out = args.out
    paths = {
        "dump": args.dump,
        "ipamj": args.ipamj,
        "acgjm": args.acgjm,
        "ai-catalog": args.ai_catalog,
        "overlay-kage": args.overlay_kage,
        "mincho-params": ROOT / "presets/mincho-v6.json",
        "gothic-params": ROOT / "presets/gothic-v4.json",
    }
    inputs = {k: digest(v) for k, v in paths.items()}
    inputs["cli"] = digest(args.cli)
    if args.draft:
        refs, edit = proposal(read(args.draft), inputs["dump"])
        inputs["draft"] = digest(args.draft)
    else:
        refs = args.refs
        edit = None
    config = profile(*refs)
    out.mkdir(parents=True, exist_ok=False)
    rules = out / "trial.json"
    save(rules, config)

    def invoke(name, mode, *options):
        cmd = [
            str(args.cli.resolve()),
            name,
            "--parts-config",
            rules,
            "--parts-profile",
            mode,
        ]
        for k, v in paths.items():
            if name == "inspect-parts" and k.endswith("-params"):
                continue
            cmd.extend(["--" + k, v])
        subprocess.run([*cmd, *options], check=True)

    invoke(
        "inspect-parts", "what-if", "--all-affected", "--out-json", out / "parents.json"
    )
    names = inspected(read(out / "parents.json"), *refs)
    if names and not args.scope_only:
        for mode in ("default", "what-if"):
            invoke("quality-audit", mode, "--out-dir", out / mode)
    require(
        all(digest(file) == inputs[k] for k, file in paths.items()),
        "input changed during audit",
    )
    require(
        inputs["cli"] == digest(args.cli) and config == read(rules),
        "engine or profile changed during audit",
    )
    result = review(out, *refs, args.scope_only)
    result.update(inputs=inputs, local=edit)
    save(out / "review.json", result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--refs", nargs=2, metavar=("BEFORE", "AFTER"))
    group.add_argument(
        "--draft", type=Path, help="A review JSON from the reader. The dump must match."
    )
    for key in ("cli", "dump", "ipamj", "acgjm", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument(
        "--ai-catalog",
        type=Path,
        default=ROOT / "crates/moji-kage-editor/public/gj-catalog.json",
    )
    p.add_argument(
        "--overlay-kage", type=Path, default=ROOT / "data/public-kage-patches.json"
    )
    p.add_argument(
        "--scope-only",
        action="store_true",
        help="List affected parents without rerendering the whole family",
    )
    p.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Require a completed audit and no new warnings",
    )
    args = p.parse_args()
    if args.scope_only and args.fail_on_regression:
        p.error("An impact inventory alone cannot check regressions")
    try:
        result = request(args)
    except (
        KeyError,
        TypeError,
        ValueError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        p.error(str(exc))
    print(
        result["verdict"],
        len(result["parents"]),
        "affected parents",
        args.out / "review.json",
    )
    if (result["local"] or {}).get("frameChanged"):
        print(
            "The edited box belongs only to this draft. The profile preserves existing reference boxes."
        )
    for v in result.get("ivs", {}).get("affected", []):
        if v["added"]:
            print(*v["key"], *v["margin"], *v["added"])
    if args.fail_on_regression and result["verdict"] != "manual-review":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

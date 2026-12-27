"""Release checks for the two-face Gothic VF, including actual substitutions and advances."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTCollection, TTFont

if __package__:
    from . import gothic_variants
    from .audit_gothic import CASES, audit
    from .classify_ipamj import build_reach
    from .gothic_data import ROOT, digest, save
    from .gothic_feedback import review_status
    from .gothic_screen import read_screen, regressions, screen_ids
    from .gothic_sources import Sources
    from .gothic_spikes import find
    from .gothic_sweep import GEOMETRY, pixel_failures, summarize_native, verify_reports
else:
    import gothic_variants
    from audit_gothic import CASES, audit
    from classify_ipamj import build_reach
    from gothic_data import ROOT, digest, save
    from gothic_feedback import review_status
    from gothic_screen import read_screen, regressions, screen_ids
    from gothic_sources import Sources
    from gothic_spikes import find
    from gothic_sweep import GEOMETRY, pixel_failures, summarize_native, verify_reports

DATA = Path(__file__).resolve().parents[3] / "data"
TABLES = ("cmap", "GDEF", "GPOS", "GSUB", "BASE", "STAT", "HVAR", "avar", "fvar")


def codepoints(seq):
    return tuple(int(x.removeprefix("U+"), 16) for x in seq.split())


def shape(font, cps, *, vert=False, jp90=False):
    buf = hb.Buffer()
    buf.add_codepoints(list(cps))
    buf.guess_segment_properties()
    if vert:
        buf.direction = "ttb"
    hb.shape(font, buf, {"jp90": True} if jp90 else {})
    return [x.codepoint for x in buf.glyph_infos]


def harfbuzz(path, index=0):
    return hb.Font(hb.Face(hb.Blob.from_file_path(str(path)), index))


def layout(font, base, mj, current):
    original = build_reach(mj)
    overrides = json.loads((DATA / "jisx0213-default-overrides.json").read_text())
    pup = json.loads((DATA / "backward-compat-pup.json").read_text())
    groups = {
        "ivs": [(seq, gid) for seq, gid in original.items() if len(seq) == 2],
        "default": [
            (codepoints(r["codepoint"]), original[codepoints(r["to_ivs"])])
            for r in overrides["default_overrides"]
        ],
        "jp90": [
            (codepoints(r["codepoint"]), original[codepoints(r["to_ivs"])])
            for r in overrides["jp90_substitutions"]
        ],
        "mj_pup": [
            (codepoints(r["pup"]), original[codepoints(r["ivs"])])
            for r in pup["mj_pup"]
        ],
        "combining_pup": [
            (codepoints(r["pup"]), mj.getGlyphID(r["ipamj_post_name"]))
            for r in pup["combining_pup"]
        ],
    }
    report = {}
    for name, cases in groups.items():
        wrong = [
            seq for seq, gid in cases if shape(font, seq, jp90=name == "jp90") != [gid]
        ]
        report[name] = {
            "count": len(cases),
            "errors": len(wrong),
            "examples": wrong[:8],
        }
    inputs = build_reach(current)
    for vert in (False, True):
        wrong = [
            seq
            for seq in inputs
            if shape(font, seq, vert=vert) != shape(base, seq, vert=vert)
        ]
        report["vertical" if vert else "horizontal"] = {
            "count": len(inputs),
            "errors": len(wrong),
            "examples": wrong[:8],
        }
    return report


def advances(before, after, source, ids, n):
    report = {}
    for w in (300, 400, 473, 500, 600, 700):
        for f in (before, after):
            f.set_variations({"wght": w})
        values = {}
        for k in ("h", "v"):
            a = getattr(before, f"get_glyph_{k}_advance")
            b = getattr(after, f"get_glyph_{k}_advance")
            values[k] = sum(a(i) != b(i) for i in range(n))
        if source is not None:
            values["origin"] = sum(
                source.get_glyph_v_origin(i)[1] != after.get_glyph_v_origin(i)[1]
                for i in ids
            )
        report[w] = values
    return report


def blank_gids(tt):
    return [
        i
        for i, name in enumerate(tt.getGlyphOrder())
        if tt["glyf"][name].numberOfContours == 0
    ]


def varying_advances(font, n):
    """Find the baseline's variable horizontal advances, including its Latin HVAR."""
    font.set_variations({"wght": 400})
    regular = [font.get_glyph_h_advance(g) for g in range(n)]
    changed = set()
    for w in (300, 700):
        font.set_variations({"wght": w})
        changed.update(
            i for i, v in enumerate(regular) if v != font.get_glyph_h_advance(i)
        )
    return changed


def sweep(folder, font_hash, index, tt, expected_metrics):
    rows, pixels = verify_reports(folder, font_hash, index, len(tt.getGlyphOrder()))
    native = summarize_native(rows)
    checks = [k for k in GEOMETRY if native[k]]
    checks.extend(pixel_failures(pixels, tt, index))
    changed = {i for i, row in rows.items() if row["metrics"]}
    if changed != expected_metrics:
        checks.append("metrics")
    if blank_gids(tt) != pixels["summary"]["blank"]:
        checks.append("blank")
    return {"native": native, "pixels": pixels["summary"], "failed": checks}


def verify(args):
    ss = Sources(args.proto)
    src = harfbuzz(ss.mj)
    plan = ss.plan()
    result = {
        "sha256": digest(args.font),
        "base": digest(args.base),
        "bytes": args.font.stat().st_size,
        "failed": [],
    }
    failed = result["failed"]
    if result["bytes"] > 128_000_000:
        failed.append("size")
    with (
        TTFont(ss.mj, lazy=True) as mj,
        TTCollection(args.font, lazy=True) as candidate,
        TTCollection(args.base, lazy=True) as baseline,
    ):
        if len(candidate.fonts) != 2 or len(baseline.fonts) != 2:
            raise ValueError("Expected MJ and GJ")
        for i, (cur, old) in enumerate(
            zip(candidate.fonts, baseline.fonts, strict=True)
        ):
            order = cur.getGlyphOrder()
            if order != old.getGlyphOrder() or (not i and order != mj.getGlyphOrder()):
                raise ValueError(f"Changed GID order for face {i}")
            changed = [
                t
                for t in TABLES
                if (t in old) != (t in cur)
                or (t in old and old.reader[t] != cur.reader[t])
            ]
            if changed:
                failed.append(f"tables-{i}")
            a, b = harfbuzz(args.base, i), harfbuzz(args.font, i)
            if i == 0:
                if getattr(args, "variants", False):
                    result["variants"] = gothic_variants.check(
                        mj, old, cur, ss.mj, args.base, args.font
                    )
                    if result["variants"]["issues"]:
                        failed.append("variant-contrast")
                result["shaping"] = layout(b, a, mj, cur)
                failed.extend(k for k, v in result["shaping"].items() if v["errors"])
            metrics = advances(a, b, src if i == 0 else None, plan, len(order))
            if any(any(rec.values()) for rec in metrics.values()):
                failed.append(f"metrics-{i}")
            face = {"count": len(order), "tables": changed, "metrics": metrics}
            face["spikes"] = find(args.font, i)
            if face["spikes"]:
                failed.append(f"spikes-{i}")
            if blank_gids(old) != blank_gids(cur):
                failed.append(f"blank-{i}")
            if args.sweep:
                checks = sweep(
                    args.sweep,
                    result["sha256"],
                    i,
                    cur,
                    varying_advances(a, len(order)),
                )
                face["sweep"] = checks
                failed.extend(f"face-{i}-{key}" for key in checks["failed"])
            result[f"face-{i}"] = face
    if args.screen:
        hashes = {
            "candidate": result["sha256"],
            "base": result["base"],
            "source": digest(ss.mj),
        }
        summary, _ = read_screen(args.screen, screen_ids(plan), hashes)
        result["screen"] = summary
        failed.extend("screen-" + key for key in regressions(summary))
    if args.review:
        counts = tuple(result[f"face-{i}"]["count"] for i in range(2))
        reviews = review_status(args.review, counts, result["base"], result["sha256"])
        result["reviews"] = reviews
        if reviews["fix"]:
            failed.append("review")
    regression = audit(args.font, ss.mj, CASES)
    result["regressions"] = {k: v for k, v in regression.items() if k != "rows"}
    if regression["flagged"]:
        failed.append("regression")
    result["geometry_checked"] = bool(args.sweep)
    if digest(args.font) != result["sha256"] or digest(args.base) != result["base"]:
        raise ValueError("Font changed during verification")
    save(args.report, result)
    print(result["sha256"], result["bytes"], "review", failed, flush=True)
    return failed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--sweep", type=Path)
    p.add_argument(
        "--variants",
        action="store_true",
        help="Detect newly indistinguishable IVS glyphs at five weights",
    )
    p.add_argument(
        "--screen", type=Path, help="Check all text-size totals against the baseline"
    )
    p.add_argument(
        "--review",
        type=Path,
        action="append",
        default=[],
        help="Apply exported review decisions (repeatable)",
    )
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--report-only", action="store_true")
    args = p.parse_args()
    if not args.sweep and not args.report_only:
        p.error("Supply the final --sweep directory or use --report-only")
    protected = [args.base, args.font, *args.review]
    if args.screen:
        protected.extend(args.screen / n for n in ("screen.json", "screen.tsv"))
    if args.report.resolve() in {p.resolve() for p in protected}:
        p.error("Use a separate report file")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    return int(bool(verify(args)) and not args.report_only)


if __name__ == "__main__":
    raise SystemExit(main())

"""Measure actual fitted outlines against held-out IPAex or Noto teachers."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen

if __package__:
    from . import gothic_diffusion as diffusion
    from .build_full_gothic import run_glyph_transfer
    from .gothic_contacts import assign, contact_errors
    from .gothic_data import ROOT, digest, kana_family, noto_face, save
    from .gothic_fit import candidate, compile_face, edge
    from .gothic_quality import (
        compare_components,
        components,
        distant_ink,
        fit_error,
        ink,
        render,
        soft_iou,
    )
    from .gothic_train import TRANSFER, masks, read_split
    from .gothic_views import average
else:
    import gothic_diffusion as diffusion
    from build_full_gothic import run_glyph_transfer
    from gothic_contacts import assign, contact_errors
    from gothic_data import ROOT, digest, kana_family, noto_face, save
    from gothic_fit import candidate, compile_face, edge
    from gothic_quality import (
        compare_components,
        components,
        distant_ink,
        fit_error,
        ink,
        render,
        soft_iou,
    )
    from gothic_train import TRANSFER, masks, read_split
    from gothic_views import average

SIZES = (16, 32, 64, 256)
CONTACTS = ("false_join", "false_split", "contact_missed")


def predict(
    models,
    images,
    *,
    device="flex",
    transfer=TRANSFER,
    shifted=False,
    wide=False,
    blend=None,
    denoise=None,
):
    if not models:
        raise ValueError("Expected at least one model")

    def run(model, data, network):
        def once(x):
            raw = run_glyph_transfer(
                model, x, device=device, binary=transfer, wide=network
            )
            return denoise(x, raw, device) if denoise else raw

        return average(once, data) if shifted else once(data)

    if denoise is not None and (len(models) != 1 or blend or wide):
        raise ValueError("Denoising requires one standard guide")
    if blend is not None and (wide or not 0 < blend[1] < 1):
        raise ValueError(
            "The wide teacher requires a normal quad and a weight in (0,1)"
        )
    out = run(models[0], images, wide)
    if len(models) == 1 and blend is None:
        return out
    total = out.astype(np.float32)
    for model in models[1:]:
        total += run(model, images, wide)
    total /= len(models)
    if blend is not None:
        checkpoint, fraction = blend
        other = run(checkpoint, images, True)
        total = total * (1 - fraction) + other.astype(np.float32) * fraction
    return np.rint(total).astype(np.uint8)


def inputs(
    source,
    ids,
    predictions,
    face,
    models,
    device,
    transfer,
    cut,
    *,
    wide=False,
    shifted=False,
    blend=None,
    denoise=None,
):
    """No teacher data is passed to the fitter, even for rescue candidates."""
    if len(ids) != len(source) or len(predictions) != len(ids):
        raise ValueError("Unpaired input order")
    edges = [
        i for i, y in enumerate(predictions) if edge(cv2.GaussianBlur(y, (0, 0), 0.75))
    ]
    padded = {}
    if edges:
        x = np.stack(
            [
                cv2.resize(
                    render(face, ids[i], pad=32, baseline=226),
                    (256, 256),
                    interpolation=cv2.INTER_AREA,
                )
                for i in edges
            ]
        )
        padded = dict(
            zip(
                edges,
                predict(
                    models,
                    x,
                    device=device,
                    transfer=transfer,
                    wide=wide,
                    shifted=shifted,
                    blend=blend,
                    denoise=denoise,
                ),
                strict=True,
            )
        )
    for i, (s, y) in enumerate(zip(source, predictions, strict=True)):
        yield s, padded.get(i, y), i in padded, cut


def grouping(labels):
    """Ignore component numbering while preserving which source parts touch."""
    seen = {}
    return [seen.setdefault(k, len(seen) + 1) if k else 0 for k in labels]


def preserves(source, target, before, after):
    """Check both masks and both colour connectivities before switching networks."""
    if __package__:
        from .gothic_regular import validate
    else:
        from gothic_regular import validate
    if validate(source, after) or fit_error(target, after) or fit_error(before, after):
        return False
    for holes in (True, False):
        a, b = components(before, holes), components(after, holes)
        if (
            compare_components(a, b, holes).merged
            or compare_components(b, a, holes).merged
        ):
            return False
    parts = components(source, False)
    return grouping(assign(parts, before)) == grouping(assign(parts, after))


def fitted(item, refine, features):
    src, y, pad, cut = item
    result = candidate(src, y, padded=pad, cut=cut, refine=refine)
    target = result.target
    if features is not None and not pad:
        if __package__:
            from .gothic_corridors import refine as separate
        else:
            from gothic_corridors import refine as separate
        result = separate(src, y, result, features)
    return result, target


def fit_one(record):
    cv2.setNumThreads(1)
    item, refine, features, reference = record
    trial, _ = fitted(item, refine, features)
    if reference is None:
        return trial.glyph or TTGlyphPen(None).glyph(), trial.params.get(
            "image", "rejected"
        )
    old, target = fitted(reference, refine, features)
    if old.glyph is None:
        return TTGlyphPen(None).glyph(), "rejected"
    if trial.glyph is not None:
        face = compile_face([old.glyph, trial.glyph])
        if preserves(item[0], target, render(face, 1), render(face, 2)):
            return trial.glyph, "blend"
    return old.glyph, "kept-" + old.params.get("image", "standard")


def metrics(rows, src, pred, teacher, out, *, kana=False, noto=False, style=False):
    actual = compile_face([row[0] for row in out])
    measured = []
    for i, (row, x, y, (_, status)) in enumerate(
        zip(rows, src, pred, out, strict=True)
    ):
        cp = row["cp"]
        record = {
            "cp": cp,
            "group": kana_family(cp) if kana else row["radical"],
            "status": status,
        }
        for size in SIZES:
            # Noto and IPA have different hhea ascenders. Compare in the output em.
            got = render(actual, i + 1, size)
            ref = render(
                teacher,
                row["target"],
                size,
                baseline=round(actual.size.ascender / 64) if noto else None,
            )
            record[f"iou{size}"] = round(soft_iou(ref, got), 7)
        white = compare_components(components(ref, True), components(got, True), True)
        black = compare_components(
            components(ref, False), components(got, False), False
        )
        record.update(
            raw=round(soft_iou(y, ref), 7),
            mass=round(ink(got) / max(1, ink(ref)), 7),
            stroke=black.lost,
            counter=white.lost,
            merged=white.merged,
            far=distant_ink(x, got),
            lost=bool(white.lost or black.lost),
        )
        record.update(contact_errors(x, ref, got))
        if style:
            if __package__:
                from .gothic_style import measure
            else:
                from gothic_style import measure
            record["style"] = measure(got).round(7).tolist() if ink(got) else None
            record["teacher_style"] = measure(ref).round(7).tolist()
        measured.append(record)
    return measured


def summarize(rows):
    # Do not drop a rejected fit from the denominator. Its output is an empty outline.
    keys = ["raw", "mass", *(f"iou{n}" for n in SIZES)]
    means = {k: round(float(np.mean([r[k] for r in rows])), 7) for k in keys}
    counts = {
        k: sum(bool(r[k]) for r in rows)
        for k in ("stroke", "counter", "merged", "lost")
    }
    if any(k in r for k in CONTACTS for r in rows):
        for k in (*CONTACTS, "joined"):
            if not all(k in r for r in rows):
                raise ValueError("Incomplete contact evaluation")
            counts[k] = sum(r[k] for r in rows)
    if any("style" in r for r in rows):
        if __package__:
            from .gothic_style import FEATURES
        else:
            from gothic_style import FEATURES
        if not all("style" in r and "teacher_style" in r for r in rows):
            raise ValueError("Incomplete style measurements")
        # A blank fit is a failed comparison. Never silently exclude it.
        if all(r["style"] is not None for r in rows):
            v = np.array([[r["style"], r["teacher_style"]] for r in rows])
            if v.shape != (len(rows), 2, len(FEATURES)) or not np.isfinite(v).all():
                raise ValueError("Invalid style measurements")
            counts["style"] = {
                name: {
                    "candidate": round(float(a), 7),
                    "teacher": round(float(b), 7),
                    "error": round(float(e), 7),
                }
                for name, (a, b), e in zip(
                    FEATURES, v.mean(0).T, abs(v[:, 0] - v[:, 1]).mean(0), strict=True
                )
            }
        else:
            counts["style"] = None
    return {
        "count": len(rows),
        "methods": dict(Counter(r["status"] for r in rows)),
        "distant": sum(r["far"] >= 128 for r in rows),
        **means,
        **counts,
    }


def compare(base, test):
    if base["sample"] != test["sample"] or not test["rows"]:
        raise ValueError(
            "Use the same nonempty split and teachers for pairwise comparison"
        )
    a, b = base["rows"], test["rows"]
    if any(
        (s["cp"], s["group"]) != (t["cp"], t["group"])
        for s, t in zip(a, b, strict=True)
    ):
        raise ValueError("Inconsistent evaluation order")
    groups, labels = np.unique([r["group"] for r in b], return_inverse=True)
    draws = np.random.default_rng(2026).integers(
        0, len(groups), size=(20000, len(groups))
    )
    n = np.bincount(labels)[draws].sum(axis=1)
    delta = {}
    for size in SIZES:
        k = f"iou{size}"
        diff = np.array([t[k] - s[k] for s, t in zip(a, b, strict=True)])
        boot = np.bincount(labels, weights=diff)[draws].sum(axis=1) / n
        delta[k] = {
            "mean": round(float(diff.mean()), 7),
            "interval95": np.quantile(boot, [0.025, 0.975]).round(7).tolist(),
            "improved": int(np.count_nonzero(diff > 0)),
            "lower_002": int(np.count_nonzero(diff < -0.02)),
        }
    left, right = summarize(a), summarize(b)
    reasons = []
    if right["methods"].get("rejected"):
        reasons.append("rejected_fit")
    for k in ("lost", "merged", "distant"):
        if right[k] > left[k]:
            reasons.append(k)
    if ("false_join" in left) != ("false_join" in right):
        reasons.append("missing_contact_baseline")
    elif "false_join" in left:
        for k in CONTACTS:
            if right[k] > left[k]:
                reasons.append(k)
    for k, record in delta.items():
        if record["mean"] < 0:
            reasons.append(k)
    if delta["iou256"]["interval95"][0] <= 0:
        reasons.append("uncertain_iou256")
    return {"delta": delta, "review": reasons}


def evaluate(args):
    manifest = json.loads((args.data / "manifest.json").read_text())
    denoise = diffusion.sampler(args)
    settings = denoise.describe() if denoise else None
    part = args.split
    rows = read_split(args.data, part)
    blend = (args.blend_wide, args.wide_weight) if args.blend_wide else None
    feature_hash = None
    if args.corridors:
        if __package__:
            from .gothic_corridors import validate_features
        else:
            from gothic_corridors import validate_features
        feature_hash = validate_features(args.corridors, args.data / "manifest.json")
    kana = manifest.get("kind") == "kana"
    noto = part.startswith("noto-")
    if noto:
        if not args.noto:
            raise ValueError("Pass the same --noto SERIF SANS as in data preparation")
        paths = dict(zip(("serif", "sans"), args.noto, strict=True))
        original = noto_face(paths["serif"], "Serif")
        teacher = noto_face(paths["sans"], "Sans")
    else:
        paths = {
            "mj": args.proto / "sources/ipamj/ipamjm.ttf",
            "teacher" if kana else "ipaexg": args.proto
            / "sources/ipaex/IPAexfont00401/ipaexg.ttf",
        }
        original, teacher = (ft.Face(str(p)) for p in paths.values())
    for key, path in paths.items():
        if digest(path) != manifest["sources"][key]:
            raise ValueError(f"Changed data source {path}")
    ids = [r["source" if noto else "id"] for r in rows]
    src = masks(args.data / part / ("input.raw" if noto else "mj.raw"))
    batches = []
    data = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for start in range(0, len(rows), 512):
            x = src[start : start + 512]
            pred = predict(
                args.model,
                x,
                device=args.device,
                transfer=args.transfer,
                wide=args.wide,
                shifted=args.shifted,
                blend=blend,
                denoise=denoise,
            )
            batches.append(pred)
            jobs = inputs(
                x,
                ids[start : start + 512],
                pred,
                original,
                args.model,
                args.device,
                args.transfer,
                args.cut,
                wide=args.wide,
                shifted=args.shifted,
                blend=blend,
                denoise=denoise,
            )
            references = [None] * len(x)
            if args.preserve:
                raw = predict(
                    args.model,
                    x,
                    device=args.device,
                    transfer=args.transfer,
                    shifted=args.shifted,
                )
                references = inputs(
                    x,
                    ids[start : start + 512],
                    raw,
                    original,
                    args.model,
                    args.device,
                    args.transfer,
                    args.cut,
                    shifted=args.shifted,
                )
            data.extend(
                pool.map(
                    fit_one,
                    (
                        (r, not args.unfiltered, args.corridors, reference)
                        for r, reference in zip(jobs, references, strict=True)
                    ),
                    chunksize=8,
                )
            )
    if args.corridors and digest(args.corridors) != feature_hash:
        raise ValueError("Contact features changed during evaluation")
    if denoise and denoise.describe() != settings:
        raise ValueError("Denoising inputs changed during evaluation")
    scored = metrics(
        rows,
        src,
        np.vstack(batches),
        teacher,
        data,
        kana=kana,
        noto=noto,
        style=args.measure_style,
    )
    return {
        "sample": {
            "split": part,
            "mask_files": manifest["sets"][part]["files"],
            "sources": {k: digest(p) for k, p in paths.items()},
            "ft": list(ft.version()),
        },
        "models": [digest(p) for p in args.model],
        "transfer": digest(args.transfer),
        "device": args.device,
        "cut": args.cut,
        "stabilized": not args.unfiltered,
        "shifted": args.shifted,
        "wide": args.wide,
        "blend_wide": {"model": digest(blend[0]), "weight": blend[1]}
        if blend
        else None,
        "corridors": feature_hash,
        "denoise": settings,
        "preserve": args.preserve,
        "summary": summarize(scored),
        "rows": scored,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument(
        "--model",
        type=Path,
        action="append",
        required=True,
        help="Repeat to average predictions",
    )
    p.add_argument(
        "--split", choices=("valid", "test", "noto-valid", "noto-test"), default="valid"
    )
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--noto", type=Path, nargs=2, metavar=("SERIF", "SANS"))
    p.add_argument("--transfer", type=Path, default=TRANSFER)
    p.add_argument("--device", choices=("flex", "wgpu"), default="flex")
    p.add_argument(
        "--shifted",
        action="store_true",
        help="Average four input positions after undoing each translation",
    )
    p.add_argument(
        "--wide", action="store_true", help="Evaluate a wide quad checkpoint"
    )
    p.add_argument(
        "--blend-wide",
        type=Path,
        help="Mix this wide quad into the standard prediction",
    )
    p.add_argument(
        "--wide-weight",
        type=float,
        help="Fraction contributed by --blend-wide (default 0.5)",
    )
    p.add_argument(
        "--corridors",
        type=Path,
        help="Retry high-confidence joins using Gothic training pairs",
    )
    p.add_argument(
        "--preserve",
        action="store_true",
        help="Fall back to the standard model when a blend changes stroke topology",
    )
    p.add_argument("--cut", type=float, default=120.0)
    p.add_argument(
        "--unfiltered", action="store_true", help="Skip stabilization for the control"
    )
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--require-improvement", action="store_true")
    p.add_argument(
        "--measure-style",
        action="store_true",
        help="Also compare the fitted strokes with the held-out teacher",
    )
    diffusion.sampling_options(p)
    args = p.parse_args()
    if (args.blend_wide and args.wide) or (
        args.wide_weight is not None and not args.blend_wide
    ):
        p.error("Use --blend-wide with a standard quad and optional --wide-weight")
    if args.wide_weight is None:
        args.wide_weight = 0.5
    if not 0 < args.wide_weight < 1:
        p.error("--wide-weight must be in (0,1)")
    if args.preserve and not (args.blend_wide or args.denoise):
        p.error("--preserve requires --blend-wide or --denoise")
    if args.corridors and (args.cut != 120.0 or args.unfiltered):
        p.error("Contact retries require the stabilized fit at cut 120")
    if args.require_improvement and not args.baseline:
        p.error("--require-improvement requires --baseline")
    if args.out.exists() or args.workers < 1 or not 0 < args.cut < 255:
        p.error("Use a new output path, a positive worker count and a cut in (0,255)")
    cv2.setNumThreads(1)
    result = evaluate(args)
    if args.baseline:
        result["comparison"] = compare(json.loads(args.baseline.read_text()), result)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, result)
    print(json.dumps(result["summary"]), flush=True)
    if args.baseline:
        print(json.dumps(result["comparison"]))
    return int(args.require_improvement and bool(result["comparison"]["review"]))


if __name__ == "__main__":
    raise SystemExit(main())

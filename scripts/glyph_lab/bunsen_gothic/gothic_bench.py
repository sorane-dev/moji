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
    from .build_full_gothic import run_glyph_transfer
    from .gothic_contacts import contact_errors
    from .gothic_data import ROOT, digest, kana_family, noto_face, save
    from .gothic_fit import candidate, compile_face, edge
    from .gothic_quality import (
        compare_components,
        components,
        distant_ink,
        ink,
        render,
        soft_iou,
    )
    from .gothic_train import TRANSFER, masks, read_split
    from .gothic_views import average
else:
    from build_full_gothic import run_glyph_transfer
    from gothic_contacts import contact_errors
    from gothic_data import ROOT, digest, kana_family, noto_face, save
    from gothic_fit import candidate, compile_face, edge
    from gothic_quality import (
        compare_components,
        components,
        distant_ink,
        ink,
        render,
        soft_iou,
    )
    from gothic_train import TRANSFER, masks, read_split
    from gothic_views import average

SIZES = (16, 32, 64, 256)
CONTACTS = ("false_join", "false_split", "contact_missed")


def predict(
    models, images, *, device="flex", transfer=TRANSFER, shifted=False, wide=False
):
    if not models:
        raise ValueError("Expected at least one model")

    def run(model, data):
        def once(x):
            return run_glyph_transfer(
                model, x, device=device, binary=transfer, wide=wide
            )

        return average(once, data) if shifted else once(data)

    out = run(models[0], images)
    if len(models) == 1:
        return out
    total = out.astype(np.float32)
    for model in models[1:]:
        total += run(model, images)
    return np.rint(total / len(models)).astype(np.uint8)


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
                ),
                strict=True,
            )
        )
    for i, (s, y) in enumerate(zip(source, predictions, strict=True)):
        yield s, padded.get(i, y), i in padded, cut


def fit_one(record):
    cv2.setNumThreads(1)
    (src, y, pad, cut), refine = record
    result = candidate(src, y, padded=pad, cut=cut, refine=refine)
    return result.glyph or TTGlyphPen(None).glyph(), result.params.get(
        "image", "rejected"
    )


def metrics(rows, src, pred, teacher, out, *, kana=False, noto=False):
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
    part = args.split
    rows = read_split(args.data, part)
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
            )
            data.extend(
                pool.map(fit_one, ((r, not args.unfiltered) for r in jobs), chunksize=8)
            )
    scored = metrics(rows, src, np.vstack(batches), teacher, data, kana=kana, noto=noto)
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
    p.add_argument("--cut", type=float, default=120.0)
    p.add_argument(
        "--unfiltered", action="store_true", help="Skip stabilization for the control"
    )
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--require-improvement", action="store_true")
    args = p.parse_args()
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

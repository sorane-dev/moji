"""Freeze weight-transfer models on validation before opening final masters."""

import argparse
from pathlib import Path

from comparison import assemble, read
from detail_eval import calibrate
from highres import images
from metrics import save_json
from outline import roundtrip
from prepare import ROOT, digest
from quality import SIZES, compare
from study import PRECISE, score
from weight import AUDIT, control, description, infer, master_files, name_for, reference


def environment(root):
    masters = master_files(root)
    return {
        "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        "inference": digest(ROOT / "target/release/examples/glyph_transfer"),
        "inputs": {
            part: digest(root / part / "manifest.json")
            for part in (
                ("train", "validation", "test")
                if masters
                else ("train", "validation", "test", "gj")
            )
        },
        "masters": {str(w): digest(file) for w, file in masters.items()},
    }


def candidate(root, path, w):
    folder = root / name_for(path)
    plan = read(folder / f"w{w}.json")
    meta = description(path)
    actual = digest(path)
    if plan["model"] != actual or meta["model"] != actual or plan["weight"] != w:
        raise ValueError("checkpoint changed after validation")
    if path.suffix == ".npz" and meta["training"] != digest(
        root / "train/manifest.json"
    ):
        raise ValueError("different training corpus")
    if master_files(root):
        expected = {
            str(w): digest(file)
            for w, file in master_files(root).items()
            if w in meta["anchors"]
        }
        if meta.get("fonts") != expected:
            raise ValueError("different font masters")

    def observed(kind):
        report = read(folder / "validation" / f"src-{w}-{kind}.json")
        if report["settings"] != plan or report["manifest"] != digest(
            root / "validation/manifest.json"
        ):
            raise ValueError("changed validation plan")
        return score(report)

    return {
        "method": name_for(path),
        "path": str(path.resolve()),
        "model": actual,
        "meta": digest(path.with_suffix(".json")) if path.suffix == ".npz" else None,
        "side": meta.get("side", 128),
        "tuning": plan["tuning"],
        "weight": w,
        "score": observed("model"),
        "control": plan["control"],
        "baseline": observed("control"),
    }


def match_ink(estimate, expected, nominal):
    """Choose a single condition for the entire family using the known endpoints."""
    if not 400 < nominal < 700:
        raise ValueError("expected a weight between Regular and Bold")
    values = {nominal: estimate(nominal)}
    lo, hi = 400, 700
    while lo <= hi:
        mid = (lo + hi) // 2
        if mid not in values:
            values[mid] = estimate(mid)
        if values[mid] < expected:
            lo = mid + 1
        else:
            hi = mid - 1
    return min(values, key=lambda x: abs(values[x] - expected))


def density_trial(root, blind):
    w = blind["weight"]
    regular, bold = [
        reference(root, "validation", weight, 64, [256])[0][256].mean()
        for weight in (400, 700)
    ]
    target = regular + (bold - regular) * (w - 400) / 300
    src = images(root / "validation", "src", blind["side"])

    def mean(condition):
        return float(infer(Path(blind["path"]), src[:64], condition).mean())

    condition = match_ink(mean, target, w)
    spec = {**blind, "condition": condition, "method": "density-" + blind["method"]}
    tiles = apply(spec, src, w)
    # Only now consult the intermediate validation set to score this method.
    truth, _ = reference(root, "validation", w)
    ids = [r["id"] for r in read(root / "validation/manifest.json")["rows"]]
    output, nbytes, over = roundtrip(tiles, SIZES, fractional=True, factor=2, **PRECISE)
    report = compare(truth, output, over, ids)
    spec["score"] = score(report)
    report.update(settings=spec, bytes=nbytes)
    save_json(root / "weights" / f"density-{w}.json", report)
    print(
        "ink calibration",
        w,
        condition,
        round(spec["score"], 6),
        report["sizes"]["128"],
        flush=True,
    )
    return spec


def select(root, models, weights=AUDIT):
    if not models:
        raise ValueError("checkpoints required")
    out = root / "weights"
    out.mkdir(parents=True, exist_ok=True)
    file = out / "selection.json"
    plan = {"config": environment(root), "weights": {}}
    for w in weights:
        options = [candidate(root, path, w) for path in models]
        best = max(options, key=lambda d: d["score"])
        # The baseline may use a higher resolution than the selected model.
        base = max(options, key=lambda d: d["baseline"])
        chosen = {
            **best,
            "control": base["control"],
            "control_side": base["side"],
            "baseline": base["baseline"],
            "trials": {x["method"]: x["score"] for x in options},
        }
        plan["weights"][str(w)] = chosen
        print(
            w,
            chosen["method"],
            chosen["score"],
            "baseline",
            chosen["baseline"],
            flush=True,
        )
    # Separately measure interpolation without using the intermediate weight
    # even for selection or decoder calibration.
    if 300 in weights and 700 in weights:
        for w in set(weights) - {300, 700}:
            scores = {
                name: sum(plan["weights"][str(k)]["trials"][name] for k in (300, 700))
                / 2
                for name in plan["weights"]["300"]["trials"]
            }
            winner = max(scores, key=scores.get)
            model = next(path for path in models if name_for(path) == winner)
            if w in description(model).get("anchors", (300, 400, 500, 700)):
                raise ValueError("interpolation test weight used in training")
            spec = candidate(root, model, 700)
            blind = {k: spec[k] for k in ("method", "path", "side", "model", "meta")}
            blind.update(tuning=[0.0, 1.0, 0], weight=w)
            entry = plan["weights"][str(w)]
            adjusted = density_trial(root, blind)
            entry["trials"][adjusted["method"]] = adjusted["score"]
            entry["uncalibrated"] = blind
            if adjusted["score"] > entry["score"]:
                entry["alternate"] = {
                    k: entry[k]
                    for k in (
                        "method",
                        "path",
                        "side",
                        "model",
                        "meta",
                        "tuning",
                        "weight",
                        "score",
                    )
                }
                entry.update(adjusted)
            else:
                entry["alternate"] = adjusted
            print("selected", w, entry["method"], flush=True)
    if file.exists() and plan != read(file):
        raise ValueError("weight experiment already frozen")
    save_json(file, plan)


def apply(plan, src, w):
    path = Path(plan["path"])
    if plan["weight"] != w or digest(path) != plan["model"]:
        raise ValueError("changed model or weight")
    if plan["meta"] and digest(path.with_suffix(".json")) != plan["meta"]:
        raise ValueError("changed model description")
    return calibrate(infer(path, src, plan.get("condition", w)), plan["tuning"])


def audit(root, part, weights):
    if part not in ("test", "gj"):
        raise ValueError("reserved for final samples")
    plan = read(root / "weights/selection.json")
    if environment(root) != plan["config"]:
        raise ValueError("changed inputs or binaries")
    path = root / part
    meta = read(path / "manifest.json")["rows"]
    ids = [r["id"] for r in meta]
    for w in weights:
        settings = plan["weights"][str(w)]
        folder = root / f"weight-{w}" / part
        folder.mkdir(parents=True, exist_ok=True)
        raw = images(path, "src", settings["side"])
        pred = apply(settings, raw, w)
        base = control(
            images(path, "src", settings["control_side"]), settings["control"]
        )
        trials = [("control", base), (settings["method"], pred)]
        previous = ["control"]
        for other in ("uncalibrated", "alternate"):
            if other in settings:
                blind = settings[other]
                fresh = apply(blind, images(path, "src", blind["side"]), w)
                trials.append((other, fresh))
                previous.append(other)
        truth, clipped = reference(root, part, w)
        data = {}
        for name, input_tile in trials:
            masks, nbytes, over = roundtrip(
                input_tile,
                SIZES,
                fractional=True,
                factor=512 // input_tile.shape[1],
                **PRECISE,
            )
            result = compare(truth, masks, over, ids)
            result.update(
                settings=settings[name]
                if name in ("uncalibrated", "alternate")
                else settings,
                reference_overflow=clipped,
                bytes=nbytes,
                manifest=digest(path / "manifest.json"),
            )
            data[name] = result
            save_json(folder / f"{name}.json", result)
            for s, tiles in masks.items():
                tiles.tofile(folder / f"{name}-{s}.raw")
            print(
                part,
                w,
                name,
                result["sizes"]["128"],
                "passed",
                result["passed"],
                flush=True,
            )
        save_json(
            folder / "summary.json",
            assemble(meta, data, previous, settings["method"]),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["select", "test", "gj"])
    p.add_argument("models", nargs="*", type=Path)
    p.add_argument(
        "--weights", nargs="+", type=int, choices=[300, 500, 550, 700], default=AUDIT
    )
    args = p.parse_args()
    if args.action == "select":
        select(args.root, args.models, args.weights)
    else:
        audit(args.root, args.action, args.weights)

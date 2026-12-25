"""Additional Noto interpolation test with new codepoints and a fully hidden master.

Only W500 validation selects between models. No W600 images are used for
training, hyperparameters, selection, or score calibration.
"""

import argparse
import hashlib
import random
from pathlib import Path

import freetype as ft
from comparison import assemble, read
from highres import images
from metrics import save_json
from natural import previous, raster
from outline import roundtrip
from prepare import ROOT, digest, split
from quality import SIZES, compare
from study import PRECISE, score
from weight import actual_master, control, field_condition, master_files
from weight_study import apply, candidate, environment

WEIGHTS = (500, 600)
SEMIBOLD = Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-SemiBold.ttc")


def reserve(root, legacy, inverse, files):
    used = previous(root.parent, legacy, inverse / "parent-v1/frozen-split.json")
    for cohort in ("qa/test", "qa/confirm", "raster", "qa/novel"):
        used.update(
            r["codepoint"] for r in read(root.parent / cohort / "manifest.json")["rows"]
        )
    seen = set()
    for cohort in ("train", "finish/train", "validation", "test"):
        used.update(
            r["codepoint"] for r in read(root / cohort / "manifest.json")["rows"]
        )
        for tile in images(root / cohort, "src", 128):
            seen.add(hashlib.sha256(tile).digest())
    rad = {
        int(c, 16): int(r)
        for c, r in (
            line.split() for line in (inverse / "radicals.tsv").read_text().splitlines()
        )
    }
    faces = {w: ft.Face(str(files[w]), index=0) for w in (400, *WEIGHTS)}
    # Only character coverage of target files is checked at reservation.
    pool = [cp for cp in sorted(rad) if cp not in used and split(rad[cp]) == "test"]
    random.Random(469).shuffle(pool)
    selected = []
    for cp in pool:
        if any(not face.get_char_index(cp) for face in faces.values()):
            continue
        try:
            raw = raster(faces[400], faces[400].get_char_index(cp), 128)
            raster(faces[400], faces[400].get_char_index(cp), 256)
        except ValueError:
            continue
        key = hashlib.sha256(raw).digest()
        if key in seen:
            continue
        seen.add(key)
        selected.append({"codepoint": cp, "id": f"U+{cp:04X}", "radical": rad[cp]})
        if len(selected) == 768:
            break
    if len(selected) != 768:
        raise ValueError(f"not enough unused Noto characters: {len(selected)}")
    return selected


def plan(root, legacy, inverse, semi):
    path = root / "interpolation"
    path.mkdir(exist_ok=True, parents=True)
    output = path / "selection.json"
    files = {**master_files(root), 600: semi}
    rows = reserve(root, legacy, inverse, files)
    old = read(root / "weights/selection.json")
    if old["config"] != environment(root):
        raise ValueError("incompatible anchor study")
    models = {}
    for name in ("real128", "real256", "field"):
        file = root / (name + ".npz")
        if set(read(file.with_suffix(".json"))["anchors"]) & set(WEIGHTS):
            raise ValueError("interpolation weight leaked into training")
        models[name] = candidate(root, file, 500)
    # A quadratic bend in the weight axis keeps the 400 and 700 endpoints
    # fixed and applies the same offset at one and two thirds of the interval.
    source = images(root / "validation", "src", 256)
    valid = read(root / "validation/manifest.json")["rows"]
    target, _ = actual_master(files[500], 500, valid, SIZES)
    for offset in (-30, -20, -10):
        spec = {**models["field"], "condition": 500 + offset}
        pred = apply(spec, source, 500)
        masks, nbytes, overflow = roundtrip(
            pred, SIZES, fractional=True, factor=2, **PRECISE
        )
        report = compare(target, masks, overflow, [r["id"] for r in valid])
        key = f"field{offset}"
        spec.update(score=score(report), offset=offset)
        report.update(bytes=nbytes, spec=spec)
        save_json(path / (key + ".json"), report)
        models[key] = spec
        print("validation", key, spec["score"], report["sizes"]["128"], flush=True)
    winner = max(models, key=lambda name: models[name]["score"])
    settings = {
        "rows": rows,
        "config": old["config"],
        "semi": digest(semi),
        "models": models,
        "winner": winner,
        "source": digest(root / "weights/selection.json"),
    }
    if output.exists() and read(output) != settings:
        raise ValueError("weight generalization study is already fixed")
    save_json(output, settings)
    print("selected on W500 validation", winner, len(rows), flush=True)


def run(root, semi):
    folder = root / "interpolation"
    config = read(folder / "selection.json")
    initial = read(root / "weights/selection.json")
    if (
        environment(root) != config["config"]
        or digest(semi) != config["semi"]
        or digest(root / "weights/selection.json") != config["source"]
    ):
        raise ValueError("changed master or calibration")
    rows = config["rows"]
    ids = [r["id"] for r in rows]
    files = {**master_files(root), 600: semi}
    inputs, over = actual_master(files[400], 400, rows, [128, 256])
    if any(over.values()):
        raise ValueError("unexpected source clipping")
    for w in WEIGHTS:
        # Interpolate the calibrated control radius in 256px units, starting
        # from the measured W500 value. No access to the W600 master.
        def radius(k):
            s = initial["weights"][str(k)]
            return s["control"] * 256 / s["control_side"]

        _, fraction = field_condition(w)
        amount = radius(500) + (radius(700) - radius(500)) * ((w - 500) / 200)
        trials = {"control": control(inputs[256], amount)}
        for name in dict.fromkeys(["real128", "real256", "field", config["winner"]]):
            spec = config["models"][name]
            x = inputs[spec["side"]]
            trials[name] = apply(
                {**spec, "weight": w, "condition": w + spec.get("offset", 0)}, x, w
            )
        for method in ("real128", "field"):
            s = {**config["models"][method], "weight": w, "tuning": [0.0, 1.0, 0]}
            trials[method + "-neutral"] = apply(s, inputs[s["side"]], w)
        # Open the held-out targets only when all predictions are complete.
        truth, clipped = actual_master(files[w], w, rows, SIZES)
        out = folder / f"w{w}"
        out.mkdir(exist_ok=True)
        data = {}
        for name, masks in trials.items():
            tiles, nbytes, overflow = roundtrip(
                masks, SIZES, fractional=True, factor=2, **PRECISE
            )
            report = compare(truth, tiles, overflow, ids)
            report.update(
                bytes=nbytes,
                reference_overflow=clipped,
                selection=digest(folder / "selection.json"),
                fraction=fraction,
                amount=amount,
            )
            data[name] = report
            print(
                w,
                name,
                round(score(report), 6),
                report["sizes"]["128"],
                "strict",
                report["passed"],
                flush=True,
            )
            save_json(out / f"{name}.json", report)
            for s, a in tiles.items():
                a.tofile(out / f"{name}-{s}.raw")
        winner = config["winner"]
        summary = assemble(rows, data, [k for k in data if k != winner], winner)
        summary["neutral"] = assemble(
            rows, data, ["real128-neutral", "control"], "field-neutral"
        )["paired"]
        save_json(out / "summary.json", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["select", "test"])
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--inverse", type=Path, default=ROOT / "work/issue-133/inverse")
    p.add_argument("--semi", type=Path, default=SEMIBOLD)
    a = p.parse_args()
    if a.action == "select":
        plan(a.root, a.previous, a.inverse, a.semi)
    else:
        run(a.root, a.semi)

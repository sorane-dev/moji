"""Choose style transfer using rendered fonts, freeze the plan, then audit once."""

import argparse
import json
from pathlib import Path

import numpy as np
from detail_eval import as128, from_masks, measure, model, predict, reference
from highres import images
from metrics import save_json
from prepare import ROOT, digest

# An experimental ranking, not a release gate. Penalize changing a region more
# heavily than small changes in edge coverage.
IMPORTANCE = {24: 0.15, 48: 0.20, 128: 0.40, 256: 0.25}
PRECISE = {
    "trace_args": ["-a", "0.6", "-O", "0.15"],
    "font_args": ["--upem", "2048", "--no-simplify"],
}


def score(data):
    total = 0.0
    for side, w in IMPORTANCE.items():
        m = data["sizes"][str(side)]
        total += w * (
            m["iou"]
            - (0.15 * m["changed"] + 0.50 * (m["lost"] + m["overflow"])) / m["n"]
        )
    return total


def check_spec(spec):
    if (
        "finish" in spec
        and digest(Path(spec["finish"]["path"])) != spec["finish"]["sha256"]
    ):
        raise ValueError("changed finishing model")
    if "post" in spec and digest(Path(spec["post"]["path"])) != spec["post"]["sha256"]:
        raise ValueError("changed refinement model")
    if "members" in spec:
        for _, member in spec["members"]:
            check_spec(member)
        return
    checkpoint = Path(spec["checkpoint"])
    if digest(checkpoint) != spec["sha256"]:
        raise ValueError("changed model weights")
    history = json.loads((checkpoint.parent / "training.json").read_text())
    epoch = int(checkpoint.stem.split("-")[-1])
    entry = history[epoch - 1]
    if entry["epoch"] != epoch:
        raise ValueError("unexpected checkpoint sequence")
    for key in ("input", "target", "guide", "emphasis"):
        if entry.get(key) and Path(entry[key]).resolve().parent.name != "train":
            raise ValueError("refusing a model fitted outside the training pool")
    if "coarse" in spec:
        check_spec(spec["coarse"])


def previous(args):
    task = "noto" if args.root.name in ("noto", "biz", "ipa") else "mj"
    old = json.loads((args.previous / f"{task}-eval" / "selection.json").read_text())
    opt = next(
        x["options"] for x in old["finalists"] if x["options"]["kind"] == old["winner"]
    )
    spec = model(Path(opt["run"]), opt["epoch"])
    if spec["sha256"] != opt["sha256"]:
        raise ValueError("changed legacy model")
    if opt["kind"] == "phases":
        spec.update(phases=4, shift=2)
    spec.update(tuning=[opt["sigma"], opt["gain"], 0])
    measure(
        args.root,
        "validation",
        "previous",
        spec,
        reference(args.root, "validation"),
        args.label,
        view=args.view,
        tune=False,
        save_tiles=True,
    )


def load_validation(args, name):
    data = json.loads(
        (args.root / args.label / "validation" / (name + ".json")).read_text()
    )
    manifest = args.root / "validation/manifest.json"
    if data["input"] != args.view or data["manifest"] != digest(manifest):
        raise ValueError("incompatible validation results")
    if [r["id"] for r in data["rows"]] != [
        r["id"] for r in json.loads(manifest.read_text())["rows"]
    ]:
        raise ValueError("wrong reference ordering")
    check_spec(data["spec"])
    return data


def select(args):
    if not args.candidates:
        raise ValueError("provide validation candidates")
    data = {}
    for name in ["previous", *args.candidates]:
        observed = load_validation(args, name)
        data[name] = {
            "spec": observed["spec"],
            "score": score(observed),
            "sizes": observed["sizes"],
            "passed": observed["passed"],
        }
        print(name, round(score(observed), 6), observed["passed"], flush=True)
    winner = max(data, key=lambda name: data[name]["score"])
    inputs = {
        part: digest(args.root / part / "manifest.json")
        for part in ("train", "validation", "test")
    }
    plan = {
        "winner": winner,
        "methods": data,
        "manifests": inputs,
        "view": args.view,
        "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
        "inference": digest(ROOT / "target/release/examples/glyph_transfer"),
    }
    out = args.root / args.label / "selection.json"
    if out.exists() and json.loads(out.read_text()) != plan:
        raise ValueError("selection exists, use a new experiment label")
    save_json(out, plan)
    print("Selected", winner, digest(out), flush=True)


def confirm(args):
    root = args.root
    path = root / args.label / "selection.json"
    plan = json.loads(path.read_text())
    for binary, expected in (
        ("glyph_lab_otf", plan["renderer"]),
        ("glyph_transfer", plan["inference"]),
    ):
        if digest(ROOT / "target/release/examples" / binary) != expected:
            raise ValueError(f"{binary} was rebuilt after selection")
    for part, saved in plan["manifests"].items():
        if digest(root / part / "manifest.json") != saved:
            raise ValueError("changed data")
    if args.view != plan["view"]:
        raise ValueError("unexpected input domain")
    targets = reference(root, args.stage)
    for name in dict.fromkeys(["previous", plan["winner"], *args.candidates]):
        spec = plan["methods"][name]["spec"]
        check_spec(spec)
        measure(
            root,
            args.stage,
            name,
            spec,
            targets,
            args.label,
            view=args.view,
            tune=False,
            save_tiles=True,
        )
    print("Frozen plan", digest(path), flush=True)


def ensemble(args):
    if len(args.candidates) != 2:
        raise ValueError("provide two validation methods")
    specs = [load_validation(args, name)["spec"] for name in args.candidates]
    side = max(s["side"] for s in specs)
    src = images(args.root / "validation", args.view, side)
    batch = [from_masks(s, src if s["side"] == side else as128(src)) for s in specs]
    from detail_eval import double

    output_side = max(x.shape[1] for x in batch)
    a, b = [
        (double(x) if x.shape[1] != output_side else x).astype(np.float32)
        for x in batch
    ]
    targets = reference(args.root, "validation")
    for left, right in [(3, 1), (1, 1), (1, 3)]:
        spec = {
            "side": side,
            "output_side": output_side,
            "members": [(left, specs[0]), (right, specs[1])],
            **PRECISE,
        }
        name = f"{args.candidates[0]}_{args.candidates[1]}_{left}{right}"
        raw = np.rint((left * a + right * b) / (left + right)).astype(np.uint8)
        measure(
            args.root,
            "validation",
            name,
            spec,
            targets,
            args.label,
            view=args.view,
            tune=True,
            raw=raw,
            save_tiles=True,
        )


def refine(args):
    if len(args.candidates) != 1:
        raise ValueError("provide one validation method")
    parent = args.candidates[0]
    spec = load_validation(args, parent)["spec"]
    raw = predict(args.root / "validation", spec, args.view)
    targets = reference(args.root, "validation")
    # Try tracing sharper corners, denser sampling, and a small threshold sweep.
    delta = 6
    sigma, gain, offset = spec["tuning"]
    for tag, scale, alpha, change in [
        ("corner", 2, 0.1, 0),
        ("fine", 4, 0.3, 0),
        ("more", 2, 0.3, -delta),
        ("less", 2, 0.3, delta),
        ("plain", 2, 0.3, 0),
    ]:
        child = {
            **spec,
            **PRECISE,
            "trace_args": ["-a", str(alpha), "-O", "0.15"],
            "factor": scale,
            "tuning": [sigma, gain, offset + change],
        }
        measure(
            args.root,
            "validation",
            parent + "-" + tag,
            child,
            targets,
            args.label,
            view=args.view,
            tune=False,
            raw=raw,
            save_tiles=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "stage", choices=["previous", "select", "ensemble", "refine", "test", "gj"]
    )
    p.add_argument("candidates", nargs="*")
    p.add_argument("--previous", type=Path, default=ROOT / "work/issue-133/lab")
    p.add_argument("--label", default="style")
    p.add_argument("--view", choices=["src", "ref"], default="src")
    args = p.parse_args()
    {
        "previous": previous,
        "select": select,
        "test": confirm,
        "gj": confirm,
        "ensemble": ensemble,
        "refine": refine,
    }[args.stage](args)

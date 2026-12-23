"""Export the selected inference weights without any raw rasters or source fonts."""

import argparse
import json
import shutil
from pathlib import Path

from metrics import save_json
from prepare import digest

PREFIX = "@bundle/"


def transform(node, mapper):
    if isinstance(node, dict):
        return {
            k: (
                mapper(v)
                if k in ("path", "checkpoint") and isinstance(v, str)
                else transform(v, mapper)
            )
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [transform(v, mapper) for v in node]
    return node


def load(root, plan_path):
    plan = json.loads(plan_path.read_text())
    manifest = root / "bundle.json"
    if not manifest.exists():
        return plan
    hashes = json.loads(manifest.read_text())["files"]
    for key, value in hashes.items():
        file = (root / key).resolve()
        if not file.is_relative_to(root.resolve()) or digest(file) != value:
            raise ValueError(f"missing or changed bundle asset {key}")
    if str(plan_path.relative_to(root)) not in hashes:
        raise ValueError("plan not in bundle")

    def unpack(name):
        if not name.startswith(PREFIX) or name[len(PREFIX) :] not in hashes:
            raise ValueError("asset outside bundle")
        return str((root / name[len(PREFIX) :]).resolve())

    return transform(plan, unpack)


def create(root, out, outline_only=False):
    out.mkdir(parents=True, exist_ok=False)

    def copy(file, key=None):
        key = key or file.relative_to(root)
        dest = out / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and digest(dest) != digest(file):
            raise ValueError("ambiguous asset name")
        if not dest.exists():
            shutil.copyfile(file, dest)

    files = [
        "qa/train/manifest.json",
        "qa/validation/manifest.json",
        "train/manifest.json",
        "validation/manifest.json",
    ]
    files += [f"{label}/selection.json" for label in ("projection", "qa", "repair")]
    names = [
        "edge8-wide",
        "edge16-wide",
        "proxy24",
        "proxy48",
        "qa/critical24",
        "qa/critical48",
    ]
    if (root / "phase/selection.json").exists():
        files += ["qa/supplement/manifest.json", "phase/selection.json"]
        names += ["phase24", "phase48", "phase/critical24", "phase/critical48"]
    if (root / "cross/selection.json").exists():
        files.append("cross/selection.json")
    if (root / "pinned/selection.json").exists():
        files.append("pinned/selection.json")
    if (root / "voting/selection.json").exists():
        files += ["voting/selection.json", "voting/sensors.json"]
        names += [
            f"voting/{model}{size}"
            for model in ("pixel", "combine")
            for size in (24, 48, 128)
        ]
    sizes = [
        key for key in ("scale1", "scale4") if (root / key / "selection.json").is_file()
    ]
    if sizes:
        files += [f"{key}/selection.json" for key in sizes]
        files += ["scale/sensors-adaptive.json", "scale/sensors-detail.json"]
        names += ["scale/continuous", "scale/detail512"]
    if (root / "adaptive/selection.json").exists():
        files.append("adaptive/selection.json")
    if (root / "collect/selection.json").exists():
        files.append("collect/selection.json")
    if (root / "precision/selection.json").exists():
        files.append("precision/selection.json")
        names.append("edge512")
    if (root / "lattice/selection.json").exists():
        files.append("lattice/selection.json")
    if (root / "display/selection.json").exists():
        files.append("display/selection.json")
    if (root / "press/selection.json").exists():
        files.append("press/selection.json")
    from editions import FOLDERS

    for key in FOLDERS.values():
        if (root / key / "selection.json").exists():
            files.append(f"{key}/selection.json")
    if (root/"vertex13/selection.json").is_file():
        from vertex_master import WEIGHTS
        files.append(str(WEIGHTS))
    if (root / "projection512/selection.json").exists():
        from projection_net import MODELS as PROJECTORS

        files.append("projection512/fit.json")
        files.extend(
            f"projection512/{s}/sites/data.json"
            for s in ("cal_train", "cal_validation")
        )
        names.extend(f"projection512/{s}" for s in PROJECTORS)
    if (root / "font-projection/selection.json").exists():
        from projection_net import MODELS as ADAPTED

        files.append("font-projection/fit.json")
        files.extend(
            f"font-projection/{part}/index.json" for part in ("fit", "validation")
        )
        names.extend(f"font-projection/{s}" for s in ADAPTED)
    if (root / "rescan/selection.json").exists():
        from large_input import QUERY
        from rescan_net import HEADS as RESCAN_HEADS

        files.append("rescan/selection.json")
        files.extend(
            f"rescan/{part}/observations/index.json"
            for part in ("cal_train", "cal_validation")
        )
        for s in QUERY:
            files.append(f"rescan/plan-{s}.json")
            names.extend(f"rescan/read-{s}-{k}" for k in RESCAN_HEADS)
    if (root/"panels/selection.json").is_file():
        from panels_net import SEEDS as PANEL_MODELS

        files.append("panels/selection.json")
        if (root/"panels/cost.json").is_file():
            files.append("panels/cost.json")
        for seed in PANEL_MODELS:
            files.extend(f"panels/read-{seed}/model.{fmt}" for fmt in ("json","pt"))
    if (root / "peer-request/selection.json").is_file():
        files.append("peer-request/selection.json")
    if (root / "peer-retry/selection.json").is_file():
        files.append("peer-retry/selection.json")
    if (root / "peer-guard/selection.json").is_file():
        files.append("peer-guard/selection.json")
    if (root / "peer-bridge/selection.json").is_file():
        files.append("peer-bridge/selection.json")
    if (root / "peer-image/selection.json").is_file():
        from transfer_net import MODES as ADAPTERS
        from transfer_net import QUERY
        from transfer_net import SEEDS as TRANSFER

        files.append("peer-image/selection.json")
        files.extend(
            f"peer-image/{part}/inputs/index.json" for part in ("fit", "validation")
        )
        for s in QUERY:
            files.append(f"peer-image/plan-{s}.json")
            names.extend(
                f"peer-image/{s}-{m}-{k}"
                for m in ADAPTERS
                for k in range(len(TRANSFER))
            )
    if (root / "micro/selection.json").is_file():
        from micro_data import SMALL as LOW_GRIDS
        from micro_net import SEEDS as SMALL_MODELS

        files.append("micro/selection.json")
        for s in LOW_GRIDS:
            files.append(f"micro/plan-{s}.json")
            files.extend(
                f"micro/{s}/{part}/packed.json" for part in ("train", "cal_validation")
            )
            names.extend(f"micro/{s}/{k}/model" for k in SMALL_MODELS)
    if (root / "native/selection.json").exists():
        files.append("native/selection.json")
    if (root / "continuum/selection.json").exists():
        files.append("continuum/selection.json")
    if (root / "grid/sensors.json").exists():
        names.append("grid/readout")
        files.append("grid/sensors.json")
        files.extend(
            f"{mode}/selection.json"
            for mode in ("grid1", "grid4")
            if (root / mode / "selection.json").exists()
        )
    if (root / "large-input/selection.json").exists():
        from large_input_net import SEEDS as FINE_SEEDS

        files += [
            "large-input/selection.json",
            "qa/cal_train/manifest.json",
            "qa/cal_validation/manifest.json",
        ]
        names.extend(f"large-input/model-{s}" for s in FINE_SEEDS)
    for family in ("noto", "mj"):
        name = f"single/{family}/selection.json"
        if (root / name).exists():
            files.append(name)
    if (root / "cff/selection.json").exists():
        from large_input import QUERY

        files += ["cff/selection.json", "cff/profile.json"]
        names.extend(f"cff/{s}/net" for s in QUERY)
    if (root / "anchors/selection.json").exists():
        from anchor_net import ARCH

        files += [
            "anchors/fit.json",
            "anchors/selection.json",
            "anchors/cal_train/data.json",
            "anchors/cal_validation/data.json",
        ]
        names.extend(f"anchors/{k}" for k in ARCH)
    if (root / "fusion/selection.json").exists():
        from fusion_net import FINE, HEADS
        from large_input import QUERY

        files.append("fusion/selection.json")
        for size in QUERY:
            files.append(f"fusion/{size}/selection.json")
            files += [
                f"cells512/{size}/{part}/manifest.json"
                for part in ("train", "cal_validation")
            ]
            names.append(f"cells512/{size}/net-{FINE}")
            names.extend(f"fusion/{size}/head-{k}" for k in HEADS)
    if (root / "confidence/selection.json").exists():
        from confidence_net import SEEDS

        files += [
            "confidence/selection.json",
            "qa/cal_train/manifest.json",
            "qa/cal_validation/manifest.json",
        ]
        names.extend(f"confidence/prob-{s}" for s in SEEDS)
    if (root / "cells/selection.json").exists():
        from cell_net import SEEDS as CELL_SEEDS
        from cell_stack import READOUTS
        from voting import LEVELS

        files += [
            "cells/selection.json",
            "confidence/cal_train.json",
            "confidence/cal_validation.json",
        ]
        for size in LEVELS:
            files += [
                f"cells/{size}/{part}/manifest.json"
                for part in ("train", "cal_validation")
            ]
            names.extend(f"cells/{size}/net-{k}" for k in CELL_SEEDS)
            names.extend(f"cells/{size}/readout-{k}" for k in READOUTS)
    if all(
        (root / f"bridge/{mode}/selection.json").is_file()
        for mode in ("editor128", "editor256", "ft128")
    ):
        names += ["raster-model/restore", "raster-model/low24", "raster-model/low48"]
        files += [
            f"bridge/{mode}/selection.json"
            for mode in ("editor128", "editor256", "ft128")
        ]
    if not outline_only and (root / "master/selection.json").is_file():
        files += ["master/selection.json"]
        names += ["master/calibrate", "master/low24", "master/low48"]
        if (root / "master/refined/selection.json").is_file():
            files.append("master/refined/selection.json")
            names += [
                f"master/refined/{key}" for key in ("calibrate", "low24", "low48")
            ]
    for mode in ("editor128", "editor256", "ft128"):
        names.append(f"restore-{mode}")
        if mode.startswith("editor"):
            names.append(f"edge-{mode}")
        files.append(f"restoration/{mode}/frozen.json")
        if (root / f"enhanced/{mode}/selection.json").exists():
            names.append(f"coverage-{mode}")
            files.append(f"enhanced/{mode}/selection.json")
    files += [f"{name}.{suffix}" for name in names for suffix in ("npz", "json")]
    for file in files:
        copy(root / file)

    def pack(name):
        file = Path(name).resolve()
        if file.suffix not in (".npz", ".bpk"):
            raise ValueError(f"unknown model type {name}")
        key = Path("models") / file.parent.name / file.name
        copy(file, key)
        if file.suffix == ".npz":
            copy(file.with_suffix(".json"), key.with_suffix(".json"))
        elif file.parent.name == "conditional":
            copy(file.parent / "training.json", key.parent / "training.json")
        return PREFIX + str(key)

    if not outline_only:
        if (root / "master/selection.json").is_file():
            pack(root / "conditional/epoch-012.bpk")
        for label in ("style", "weights"):
            key = Path(label) / "selection.json"
            plan = json.loads((root / key).read_text())
            if label == "style":
                name = plan["winner"]
                plan = {"winner": name, "methods": {name: plan["methods"][name]}}
            else:
                plan = {
                    "weights": {
                        w: {
                            k: v
                            for k, v in record.items()
                            if k not in ("trials", "uncalibrated", "alternate")
                        }
                        for w, record in plan["weights"].items()
                    }
                }
            (out / label).mkdir()
            save_json(out / key, transform(plan, pack))
    index = {
        str(p.relative_to(out)): digest(p)
        for p in sorted(out.rglob("*"))
        if p.is_file()
    }
    save_json(
        out / "bundle.json",
        {
            "files": index,
            "outline_only": outline_only,
            "scope": "Local inference assets. Use with scripts/glyph_lab/specimen.py and the repository build.",
        },
    )
    print(
        out,
        len(index),
        "files",
        sum((out / key).stat().st_size for key in index),
        "bytes",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--outline-only", action="store_true")
    a = p.parse_args()
    create(a.root, a.out, a.outline_only)

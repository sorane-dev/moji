"""Preserve and verify the local models used for proofing.

This archive is deliberately separate from the OFL font ZIPs. Only
checkpoints, small configuration and training records are copied. No third
party fonts, glyph tensors, reference comparisons or raw KAGE files.
"""

import argparse
import shutil
from collections import Counter
from pathlib import Path

from pan_direct import MODEL_SHA
from pan_family import GJ_MODEL, SANS_MODEL, attest
from pan_full import selection
from pan_learned import MODEL
from pan_package import guard
from pan_plan import digest, read, store
from pan_replay import DATA


def archive_file(folder, base, item, allowed, checksums):
    path = Path(item)
    name = path.absolute().relative_to(base.absolute())
    guard(
        ".." not in name.parts and path.suffix in (".json", ".bpk", ".npz", ".jsonl"),
        "unknown evidence format",
    )
    dest = folder / name
    token = digest(path)
    guard(token == allowed, "changed input " + str(name))
    dest.parent.mkdir(exist_ok=True, parents=True)
    if not dest.exists():
        tmp = dest.with_suffix(dest.suffix + ".new")
        shutil.copyfile(path, tmp)
        tmp.replace(dest)
    guard(dest.is_file() and digest(dest) == token, "different copy " + str(name))
    checksums[str(name)] = token


def tensor_record(folder, teacher_manifest):
    path = folder / "manifest.json"
    rows = read(path)
    guard(
        rows["source"] == digest(teacher_manifest)
        and rows["weights"] == [300, 500, 700]
        and rows["rows"] == 16384,
        "wrong variable-font training set",
    )
    for key, file in [("data", "inputs.raw"), ("labels", "labels.raw")]:
        guard(digest(folder / file) == rows[key], "changed motion labels")
    return dict(
        pairs=rows["rows"],
        samples=rows["samples"],
        receipt=digest(path),
        input=rows["data"],
        labels=rows["labels"],
        teacher=rows.get("teacher", rows.get("fonts")),
    )


def check_post(member, lab, manifest):
    config = member["post"]
    output = Path(config["path"])
    meta = output.with_suffix(".json")
    params = read(meta)
    guard(
        output.parent.resolve() == lab.resolve()
        and params["base"]["sha256"] == member["sha256"]
        and params["training"] == digest(manifest)
        and config["sha256"] == params["sha256"] == digest(output)
        and params["width"] == config["width"]
        and params["context"] == config["context"],
        "different postfilter",
    )
    limit = params["offset"] + params["count"]
    guard(0 <= params["offset"] < limit <= len(read(manifest)["rows"]), "incomplete postfilter subset")
    parent = Path(member["checkpoint"])
    seen = set()
    while parent:
        guard(parent not in seen, "cyclic parent")
        seen.add(parent)
        item = read(parent.parent / "training.json")[int(parent.stem.split("-")[-1]) - 1]
        guard(item.get("offset", 0) + item["pairs"] <= params["offset"], "postfilter sees its own examples")
        parent = Path(item["initial"]) if item.get("initial") else None
    return output, meta


def preserve(root):
    pan = root / "pan"
    lab = root.parent / "lab2"
    teacher = lab / "noto/train/manifest.json"
    dest = root / "recipes"
    saved = {}

    def copy(item, token=None):
        archive_file(dest / "models", root.parent, item, token or digest(item), saved)

    chosen = {}
    for style in ["Mincho", "Gothic"]:
        attest(root, style)
    for label, weights, source, token in [
        ("mincho", lab / "motion/projected", lab / "motion/projected-16384", MODEL_SHA),
        ("mincho_gj_prior", lab / "motion/spatial", lab / "motion/fit-16384", GJ_MODEL),
        ("gothic", pan / "model-gothic", pan / "training-Gothic-16384", SANS_MODEL),
    ]:
        checkpoint = weights / "epoch-026.bpk"
        history = weights / "training.json"
        train = read(history)
        tensors = tensor_record(source, teacher)
        guard(
            len(train) >= 26
            and all(
                t["epoch"] == i
                and t["device"] == "wgpu"
                and t["spatial"]
                and not t["initial"]
                and t["population"] == tensors["samples"]
                for i, t in enumerate(train[:26], 1)
            ),
            "wrong motion model",
        )
        copy(checkpoint, token)
        copy(history)
        chosen[label] = dict(model=token, epoch=26, inputs=tensors)
        print(label, tensors["samples"], flush=True)
    training = lab / "train/manifest.json"
    replay = pan / "evidence/replay.json"
    trace = read(replay)
    guard(
        trace["kage"] == DATA == digest(lab / "train.json")
        and trace["n"] == len(read(training)["rows"]) == 31459,
        "wrong KAGE replay",
    )
    copy(replay)
    overlay = pan / "Gothic/GJ/transfer/meta.json"
    copy(overlay)
    for group in read(overlay)["models"].values():
        for _, member in group.get("members", [(1, group)]):
            path = Path(member["checkpoint"])
            label = member["name"]
            steps = trace["models"][label]
            for step in steps:
                guard(path and int(path.stem.split("-")[-1]) == step["epochs"], "wrong initializer")
                copy(path, step["checkpoint"])
                history = path.parent / "training.json"
                copy(history)
                row = read(history)[step["epochs"] - 1]
                path = Path(row["initial"]) if row.get("initial") else None
            guard(path is None, "incomplete history")
            chosen[label] = dict(model=member["sha256"], lineage=steps)
            if member.get("post"):
                out, meta = check_post(member, lab, training)
                copy(out, member["post"]["sha256"])
                copy(meta)
                chosen[label]["post"] = digest(out)
    trial = pan / "refinement"
    cfg = selection(root)
    guard(cfg["checkpoint"] == MODEL, "unexpected learned edition")
    copy(trial / f"warp/epoch-{cfg['epoch']:03}.bpk", MODEL)
    copy(trial / "warp/training.json")
    copy(trial / "font-selection.json", cfg["selection"])
    labels = read(trial / "train/flow.json")
    guard(
        labels["input"] == digest(trial / "train/pairs.json")
        and labels["sha"] == digest(trial / "train/flow.f32")
        and labels["rows"] == 12288,
        "different registration targets",
    )
    copy(trial / "train/flow.json")
    chosen["flow"] = dict(model=MODEL, selection=cfg, labels=labels["sha"])
    for x in [
        lab / "motion-spatial-drm.jsonl",
        lab / "projected_train-drm.jsonl",
        pan / "model-gothic-drm.jsonl",
        trial / "warp-drm.jsonl",
    ]:
        copy(x)
    store(dest / "models.json", dict(selected=chosen, files=dict(sorted(saved.items()))))
    print(len(saved), Counter(Path(k).suffix for k in saved), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    preserve(p.parse_args().root)

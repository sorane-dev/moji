"""Context-dependent predictions of white space at the edge of a fullwidth draft."""

import argparse
import json
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from prepare import EVAL_FACES, EXE, HERE, LAB, ROOT, SPECIMENS, digest
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn import functional as F

PRESETS = ROOT / "presets/type-lab"


def paths(root, external=False):
    assigned = json.loads((root / "split.json").read_text())["fonts"]
    by_name = {}
    for group in ("fonts", "external") if external else ("fonts",):
        for name, sha in json.loads((HERE / (group + ".json")).read_text()).items():
            path = root / "sources" / group / name
            if path.suffix in (".ttf", ".ttc"):
                if digest(path) != sha:
                    raise ValueError(f"unexpected input {path}")
                by_name[path.stem] = path
    training = {
        k: v for k, v in by_name.items() if assigned.get(k, "held-out") != "held-out"
    }
    return training, by_name


def shuffled(root, key):
    if key == "additional":
        used = set((root / "common.txt").read_text())
        chars = [c for c in (root / "jis.txt").read_text() if c not in used]
    else:
        chars = [
            c
            for c in (root / (key + ".txt")).read_text()
            if c not in SPECIMENS or key != "test"
        ]
    order = np.random.default_rng(2283).permutation(len(chars))
    text = root / "rhythm" / (key + ".txt")
    text.parent.mkdir(parents=True, exist_ok=True)
    text.write_text("".join(chars[i] for i in order))
    return text


def extract(root):
    train, _ = paths(root)
    for part, copies in (("train", 3), ("val", 1)):
        subprocess.run(
            [
                EXE,
                "rhythm",
                "--dict",
                root / "dictionary.json",
                "--out",
                root / "rhythm" / part,
                "--copies",
                str(copies),
                "--chars",
                shuffled(root, part),
                *train.values(),
            ],
            cwd=ROOT,
            check=True,
        )


def train(args, held=None, variant="full"):
    root, device = args.root, args.device
    train_faces, _ = paths(root)
    split = json.loads((root / "split.json").read_text())["fonts"]

    def batch(stage, copies):
        arrays = []
        for face in sorted(train_faces):
            if held and (face.split("-")[0] == held) != (stage == "val"):
                continue
            x = np.fromfile(
                root / "rhythm" / stage / (face + ".bin"), dtype="<f4"
            ).reshape(-1, 161)
            assert len(x) == split[face][stage] * 4 * copies
            if variant != "full":
                # Withhold face-specific frame, counters, brush and tip.
                x[:, 12:23] = 0
                x[:, 32:41] = 0
            if variant == "shape":
                x[:, 9:12] = 0
            arrays.append(x)
        return torch.as_tensor(np.concatenate(arrays), device=device)

    samples = batch("train", 3)
    val = batch("val", 1)
    torch.manual_seed(73177)
    net = nn.Sequential(
        nn.Linear(160, 128), nn.SiLU(), nn.Linear(128, 64), nn.SiLU(), nn.Linear(64, 1)
    ).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0015, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, 0.002, total_steps=args.steps, pct_start=0.07
    )
    n = args.batch
    folder = root / "rhythm"
    best = float("inf")
    model = folder / "rhythm.safetensors"
    meta = {
        "steps": args.steps,
        "batch": n,
        "train": len(samples),
        "val": len(val),
        "seed": 73177,
        "permutation": 2283,
        "model": digest(PRESETS / "optics.safetensors"),
        "parameters": sum(v.numel() for v in net.parameters()),
        "inputs": sorted(train_faces),
    }

    def mae(error):
        return error.reshape(-1, 2, 2).abs().mean((0, 2)).detach().cpu().tolist()

    meta["baseline"] = mae(val[:, -1])
    if not held:
        print(meta, flush=True)
    start = perf_counter()
    for i in range(1, args.steps + 1):
        ix = torch.randint(len(samples), (n,), device=device)
        x = samples[ix]
        pred = net(x[:, :160]).squeeze(-1)
        loss = F.smooth_l1_loss(pred, x[:, -1] / 3.0, beta=0.4)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        if i % 500 == 0 or i in (10, 100, args.steps):
            with torch.no_grad():
                corr = 3 * torch.cat(
                    [net(row[:, :160]).squeeze(-1) for row in val.split(8192)]
                )
                stats = mae(val[:, -1] - corr.clamp(-3, 3))
            if held:
                if i == args.steps:
                    return {
                        "without": held,
                        "variant": variant,
                        "baseline": meta["baseline"],
                        "mae": stats,
                    }
                continue
            print(i, round(perf_counter() - start, 2), loss.item(), stats, flush=True)
            if sum(stats) < best:
                best = sum(stats)
                save_file(net.state_dict(), model)
                meta.update(best_step=i, validation=stats)
    # Preserve one stable native architecture. Dropped channels are zero
    # both during fitting and in the exported input projection.
    state = load_file(model)
    dropped = []
    if variant != "full":
        dropped = list(range(9 if variant == "shape" else 12, 23)) + list(range(32, 41))
        state["0.weight"][:, dropped] = 0.0
        save_file(state, model)
    meta.update(
        variant=variant,
        dropped=dropped,
        sha256=digest(model),
        peak_mib=round(torch.cuda.max_memory_allocated() / 2**20)
        if device == "cuda"
        else None,
    )
    # A reproducible parity fixture from the validation split.
    net.load_state_dict(load_file(model))
    with torch.no_grad():
        x = val[[184, 13943, 8429, 19578], :160].cpu()
        y = net.cpu()(x).flatten().tolist()
    meta["parity"] = {"x": x.tolist(), "y": y}
    (folder / "training.json").write_text(json.dumps(meta, indent=2) + "\n")


def export(args):
    folder = args.root / "rhythm"
    args.preset.mkdir(exist_ok=True, parents=True)
    meta = json.loads((folder / "training.json").read_text())
    if digest(folder / "rhythm.safetensors") != meta["sha256"]:
        raise ValueError("inconsistent training log")
    for src, dest in (
        ("rhythm.safetensors", "rhythm.safetensors"),
        ("training.json", "rhythm-training.json"),
    ):
        shutil.copyfile(folder / src, args.preset / dest)
        (args.preset / dest).chmod(0o644)


def cross_validate(args):
    # Generator frozen throughout. Only the fitting network loses a family.
    ids, _ = paths(args.root)
    groups = sorted({n.split("-")[0] for n in ids})
    rows = []
    for family in groups:
        for variant in ("full", "simple", "shape"):
            answer = train(args, family, variant)
            rows.append(answer)
            print(answer, flush=True)
    (args.root / "rhythm/cv.json").write_text(
        json.dumps({"steps": args.steps, "results": rows}, indent=2) + "\n"
    )


def assess(args):
    root = args.root
    folder = root / "rhythm"
    weights = args.preset / "rhythm.safetensors"
    meta = json.loads((args.preset / "rhythm-training.json").read_text())
    if (
        digest(weights) != meta["sha256"]
        or digest(PRESETS / "optics.safetensors") != meta["model"]
    ):
        raise ValueError("incompatible fitting or generator model")
    train, all_faces = paths(root, external=True)
    report = {
        "model": meta["model"],
        "sha256": meta["sha256"],
        "dictionary": digest(root / "dictionary.json"),
        "sets": {},
    }
    for key, names in (("test", list(all_faces)), ("additional", list(EVAL_FACES[:2]))):
        directory = folder / key
        text = shuffled(root, key)
        if not args.reuse:
            subprocess.run(
                [
                    EXE,
                    "rhythm",
                    "--dict",
                    root / "dictionary.json",
                    "--out",
                    directory,
                    "--chars",
                    text,
                    "--evaluate",
                    weights,
                    *[all_faces[name] for name in names],
                ],
                cwd=ROOT,
                check=True,
            )
        buckets = defaultdict(list)
        per_face = {}
        for name in names:
            records = [
                json.loads(line)
                for line in (directory / (name + ".jsonl")).read_text().splitlines()
            ]
            group = (
                "training"
                if name in train
                else "biz"
                if name.startswith("BIZ")
                else "medium"
                if name.startswith("Noto")
                else "external"
            )
            for bucket in [group, "all"] + ["eight"] * (name in EVAL_FACES):
                buckets[bucket].extend(records)
            per_face[name] = summary(records)
        groups = {k: summary(v) for k, v in buckets.items()}
        report["sets"][key] = {
            "text": digest(text),
            "groups": groups,
            "fonts": per_face,
        }
        for group, s in groups.items():
            print(
                key,
                group,
                s["n"],
                [
                    [
                        s[k][v]
                        for v in (
                            "before",
                            "other_context",
                            "after",
                            "improved",
                            "worse",
                        )
                    ]
                    for k in ("horizontal", "vertical")
                ],
                flush=True,
            )
    (folder / "results.json").write_text(json.dumps(report, indent=2) + "\n")


def summary(rows):
    result = {"n": len(rows)}

    def avg(x):
        return round(float(np.mean(x)), 5)

    for j, name in enumerate(
        ("horizontal", "vertical", "draft_horizontal", "draft_vertical")
    ):
        before, after, other, changes, metrics = zip(
            *(r[2][j] for r in rows), strict=True
        )
        delta = np.asarray(before) - np.asarray(after)
        result[name] = {
            "before": avg(before),
            "after": avg(after),
            "other_context": avg(other),
            "changed": sum(c is not None for c in changes),
            "improved": int((delta > 1e-4).sum()),
            "worse": int((delta < -1e-4).sum()),
            "ink_center_span": [
                np.round(np.mean(x, axis=0), 5).tolist()
                for x in ([r[1] for r in rows], metrics)
            ],
        }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["extract", "train", "test", "cv", "export"])
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--variant", choices=["full", "simple", "shape"], default="shape")
    p.add_argument("--batch", type=int, default=2048)
    p.add_argument("--steps", type=int, default=12000)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--preset", type=Path, default=PRESETS)
    args = p.parse_args()
    if args.device == "cpu":
        torch.set_num_threads(6)
    if args.action == "train":
        train(args, variant=args.variant)
    elif args.action == "export":
        export(args)
    elif args.action == "cv":
        cross_validate(args)
    elif args.action == "test":
        assess(args)
    else:
        extract(args.root)

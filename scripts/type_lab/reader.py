"""Independent printed-kanji identification test. Real fonts only during training."""

import argparse
import csv
import json
import subprocess
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from PIL import ImageFont
from prepare import EVAL_FACES, EXE, HERE, LAB, ROOT, SPECIMENS, digest
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn import functional as F

SIZES = (48, 24, 16)


def faces(root):
    versions = json.loads((HERE / "fonts.json").read_text())
    for name, sha in versions.items():
        path = root / "sources/fonts" / name
        if path.suffix not in (".ttc", ".ttf"):
            continue
        if digest(path) != sha:
            raise ValueError(f"unknown font version {path}")
        label = path.stem
        split = "train"
        if label.startswith("BIZUD"):
            split = "test"
        elif label in ("NotoSerifCJK-Medium", "NotoSansCJK-Medium"):
            split = "val"
        yield label, path, split


def render(path, chars, sizes):
    """Freetype raster at actual pixel sizes. One common, fixed em and baseline."""
    result = np.zeros((len(sizes), len(chars), 48, 48), np.uint8)
    for i, n in enumerate(sizes):
        if hasattr(path, "seek"):
            path.seek(0)
        font = ImageFont.truetype(path, size=n, layout_engine=ImageFont.Layout.BASIC)
        for j, c in enumerate(chars):
            pix, (l, t) = font.getmask2(c, mode="L", anchor="ls")
            w, h = pix.size
            a = np.frombuffer(bytes(pix), np.uint8).reshape(h, w)
            t += round(0.88 * n)
            x, y = max(0, l), max(0, t)
            b = np.zeros((n, n), np.uint8)
            b[y : min(n, t + h), x : min(n, l + w)] = a[
                y - t : min(h, n - t), x - l : min(w, n - l)
            ]
            if not b.any():
                raise ValueError(f"empty {path} {c}")
            result[i, j] = b.repeat(48 // n, 0).repeat(48 // n, 1)
    return result


def prepare(root):
    # Missing characters are skipped; no label is assigned to .notdef.
    chars = (root / "common.txt").read_text()
    index = {c: i for i, c in enumerate(chars)}
    for name, path, split in faces(root):
        file = root / "reader" / (name + ".npz")
        with open(root / "samples" / (name + ".jsonl")) as f:
            next(f)
            subset = [json.loads(line)[0] for line in f]
        ids = np.asarray([index[c] for c in subset], np.int64)
        images = render(path, subset, SIZES)
        np.savez(file, x=images, y=ids)
        print(split, name, len(ids), flush=True)


def merge(x):
    # Non-overlapping 2 by 2 patch merging. Pure matrix products on older GPUs.
    b, n, _, h = x.shape
    return (
        x.reshape(b, n // 2, 2, n // 2, 2, h)
        .transpose(2, 3)
        .reshape(b, n // 2, n // 2, 4 * h)
    )


class Stage(nn.Module):
    def __init__(self, inp, out):
        super().__init__()
        self.join = nn.Sequential(nn.Linear(4 * inp, out), nn.LayerNorm(out), nn.GELU())
        self.shift = nn.Sequential(
            nn.Linear(4 * out, out), nn.LayerNorm(out), nn.GELU(), nn.Linear(out, out)
        )

    def forward(self, x):
        x = self.join(merge(x))
        # Exchange features with immediate neighbours without circular padding.
        b, n, _, d = x.shape
        y = F.pad(x, (0, 0, 1, 1, 1, 1))
        shifted = merge(y)
        z = self.shift(shifted).reshape(b, n // 2 + 1, n // 2 + 1, 2, 2, d // 4)
        z = z.transpose(2, 3).reshape(b, n + 2, n + 2, d // 4)[:, 1:-1, 1:-1]
        return torch.cat([x, z], dim=-1)


class Reader(nn.Module):
    def __init__(self, classes):
        super().__init__()
        self.body = nn.Sequential(Stage(1, 16), Stage(20, 48), Stage(60, 96))
        self.head = nn.Sequential(
            nn.Flatten(),
            nn.Linear(4320, 512),
            nn.LayerNorm(512),
            nn.GELU(),
            nn.Dropout(0.15),
            nn.Linear(512, classes),
        )

    def forward(self, x):
        x = x.float() / 255
        return self.head(self.body(x.unsqueeze(-1)))


@torch.no_grad()
def read(net, x, y):
    net.eval()
    logits = torch.cat([net(b) for b in x.split(256)])
    top = logits.topk(3).indices
    correct = top == y[:, None]
    stats = {
        "count": len(y),
        "correct": int(correct[:, 0].sum()),
        "top3": int(correct.any(-1).sum()),
        "ce": round(F.cross_entropy(logits, y).item(), 6),
    }
    return stats, top.cpu().numpy()


def train(args):
    root, device = args.root, args.device
    labels = (root / "common.txt").read_text()
    directory = root / "reader"
    torch.manual_seed(31415)
    splits = {"train": [], "val": []}
    for name, _, part in faces(root):
        if part not in splits:
            continue
        with np.load(directory / (name + ".npz")) as a:
            splits[part].append((a["x"], a["y"]))

    def load(part):
        xs, ys = zip(*splits.pop(part))
        return (
            torch.as_tensor(np.concatenate(xs, 1), device=device),
            torch.as_tensor(np.concatenate(ys), device=device),
        )

    x, y = load("train")
    test, truth = load("val")
    assert y.unique().numel() == len(labels)
    # All labels are represented here, even those withheld from the generator.
    net = Reader(len(labels)).to(device)
    path = directory / "reader.safetensors"
    steps, batch = args.steps, args.batch
    opt = torch.optim.AdamW(net.parameters(), lr=0.0015, weight_decay=0.01)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(
        opt, 0.002, total_steps=steps, pct_start=0.08
    )
    best = float("inf")
    log = []
    start = perf_counter()
    print(
        "data",
        x.shape,
        "parameters",
        sum(p.numel() for p in net.parameters()),
        flush=True,
    )
    for step in range(1, steps + 1):
        net.train()
        ids = torch.randint(x.shape[1], (batch,), device=device)
        scale = torch.randint(len(SIZES), (batch,), device=device)
        ink = x[scale, ids]
        # Random sub-em translation. Strength and phase may vary within a size.
        offset = torch.randint(5, (batch, 2), device=device)
        pos = torch.arange(48, device=device)
        yy = pos[None, :, None] + offset[:, 0, None, None]
        xx = pos[None, None, :] + offset[:, 1, None, None]
        batch_i = torch.arange(batch, device=device)[:, None, None]
        ink = F.pad(ink, (2, 2, 2, 2))[batch_i, yy, xx]
        gain = 0.82 + 0.4 * torch.rand(batch, 1, 1, device=device)
        ink = (ink * gain).clamp_max(255)
        logits = net(ink)
        loss = F.cross_entropy(logits, y[ids], label_smoothing=0.025)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        scheduler.step()
        if step in (10, 100) or step % 500 == 0 or step == steps:
            with torch.no_grad():
                stats = [read(net, z, truth)[0] for z in test]
            score = sum(r["ce"] for r in stats)
            log.append(
                {
                    "step": step,
                    "seconds": round(perf_counter() - start, 1),
                    "loss": round(loss.item(), 4),
                    "val": stats,
                }
            )
            if score < best:
                best = score
                save_file(net.state_dict(), path)
                best_step = step
            info = {
                "seed": 31415,
                "train": len(y),
                "val": len(truth),
                "batch": batch,
                "steps": steps,
                "best_step": best_step,
                "sizes": SIZES,
                "torch": str(torch.__version__),
                "device": device,
            }
            (directory / "reader.json").write_text(
                json.dumps({"info": info, "log": log}, indent=2) + "\n"
            )
            print(log[-1], flush=True)


METHODS = ("real", "standard", "probes", "sampled", "unprotected", "flow")


def evaluation_chars(root):
    return "".join(c for c in (root / "test.txt").read_text() if c not in SPECIMENS)


def generate(root):
    """Draw the *exported TTFs*, once per method and face, outside training."""
    run = root / "reader"
    chars = evaluation_chars(root)
    text = run / "queries.txt"
    text.write_text(chars)
    # Auto-hinting can depend on glyphs elsewhere in the font, even for
    # identical outlines. Keep the repertoire fixed and vary the method.
    inventory = root / "jis.txt"
    for face in EVAL_FACES:
        for method in METHODS[1:]:
            directory = run / face / method
            command = [
                EXE,
                "draw",
                "--dict",
                root / "dictionary.json",
                "--chars",
                inventory,
                "--face",
                face,
                "--font-only",
                "--out",
                directory,
            ]
            if method != "flow":
                command += ["--comparison", method]
            subprocess.run(command, check=True)
            ttf = directory / "proof.ttf"
            images = render(ttf, chars, SIZES)
            np.savez(
                directory / "test.npz",
                x=images,
                sha=digest(ttf),
                inventory=digest(inventory),
                queries=digest(text),
            )
        print(face, flush=True)


def test(args):
    root, device = args.root, args.device
    codes = (root / "common.txt").read_text()
    directory = root / "reader"
    net = Reader(len(codes)).to(device)
    model = directory / "reader.safetensors"
    net.load_state_dict(load_file(model))
    net.eval()
    chars = evaluation_chars(root)
    if (directory / "queries.txt").read_text() != chars:
        raise ValueError("run the generate stage for this split")
    y = torch.tensor([codes.index(c) for c in chars], device=device)
    summary = json.loads((directory / "reader.json").read_text())["info"]
    summary.update(
        sha256=digest(model),
        queries=len(chars),
        classes=len(codes),
        samples=digest(directory / "queries.txt"),
        inventory=digest(root / "jis.txt"),
        exported_characters=len((root / "jis.txt").read_text()),
        generator=digest(ROOT / "presets/type-lab/optics.safetensors"),
    )
    stats = summary["scores"] = {}
    audit = []
    for face in EVAL_FACES:
        with np.load(directory / (face + ".npz")) as data:
            assert np.array_equal(np.arange(len(codes)), data["y"])
            real = data["x"][:, y.cpu().numpy()]
        stats[face] = {}
        for method in METHODS:
            if method == "real":
                x = real
            else:
                folder = directory / face / method
                with np.load(folder / "test.npz") as data:
                    assert digest(folder / "proof.ttf") == str(data["sha"])
                    assert summary["inventory"] == str(data["inventory"])
                    assert summary["samples"] == str(data["queries"])
                    x = data["x"]
            metrics = stats[face][method] = {}
            for size, img in zip(SIZES, x, strict=True):
                s, top = read(net, torch.as_tensor(img, device=device), y)
                metrics[size] = s
                for c, ids in zip(chars, top, strict=True):
                    audit.append(
                        [
                            face,
                            method,
                            size,
                            c,
                            f"U+{ord(c):04X}",
                            *[codes[i] for i in ids],
                        ]
                    )
    with (directory / "classification.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["face", "method", "size", "query", "unicode", "first", "second", "third"]
        )
        w.writerows(audit)
    summary["groups"] = {}
    for group, faces in (("all", EVAL_FACES), ("held", EVAL_FACES[4:])):
        totals = summary["groups"][group] = {}
        for method in METHODS:
            totals[method] = {}
            for size in SIZES:
                results = [stats[f][method][size] for f in faces]
                totals[method][size] = {
                    k: sum(r[k] for r in results) for k in ("correct", "top3", "count")
                }
            print(group, method, totals[method])
    (directory / "results.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "train", "generate", "test"])
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--steps", type=int, default=10000)
    p.add_argument("--batch", type=int, default=256)
    args = p.parse_args()
    (args.root / "reader").mkdir(exist_ok=True, parents=True)
    if args.device == "cpu":
        torch.set_num_threads(6)
    if args.action == "prepare":
        prepare(args.root)
    elif args.action == "generate":
        generate(args.root)
    elif args.action == "train":
        train(args)
    else:
        test(args)

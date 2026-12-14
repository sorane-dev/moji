"""Can a different text cue the same face? Contrastive visual comparison, real faces only."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from prepare import EVAL_FACES, LAB, PROBES, ROOT, digest
from reader import METHODS, Stage, evaluation_chars, faces
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn import functional as F


class Texture(nn.Module):
    """Spatially pooled multiscale activations. Never receives a character id."""

    def __init__(self):
        super().__init__()
        self.stages = nn.ModuleList([Stage(1, 16), Stage(20, 32), Stage(40, 64)])
        self.project = nn.Sequential(
            nn.LayerNorm(280), nn.Linear(280, 160), nn.SiLU(), nn.Linear(160, 64)
        )

    def forward(self, pixels):
        x = pixels.float().unsqueeze(-1) / 255
        summaries = []
        for stage in self.stages:
            x = stage(x)
            summaries.extend((x.mean((1, 2)), x.square().mean((1, 2))))
        return F.normalize(self.project(torch.cat(summaries, dim=-1)), dim=-1)


def real(root, chosen, chars):
    """Use only the intersection so missing-glyph patterns cannot cue a style."""
    all_chars = (root / "common.txt").read_text()
    idx = [all_chars.index(c) for c in chars]
    images, orders = [], []
    for f in chosen:
        with np.load(root / "reader" / (f + ".npz")) as a:
            positions = np.full(len(all_chars), -1)
            positions[a["y"]] = np.arange(len(a["y"]))
            orders.append(positions[idx])
            images.append(a["x"][0])
    keep = (np.asarray(orders) >= 0).all(0)
    return np.stack([im[ids[keep]] for im, ids in zip(images, orders, strict=True)])


def average(x):
    return F.normalize(x.mean(-2), dim=-1)


@torch.no_grad()
def encode(net, data):
    n, m = data.shape[:2]
    result = torch.cat([net(batch) for batch in data.reshape(-1, 48, 48).split(256)])
    return result.view(n, m, -1)


def train(args):
    root, device = args.root, args.device
    ids = [name for name, _, split in faces(root) if split == "train"]
    folder = root / "texture"
    folder.mkdir(exist_ok=True, parents=True)

    def part(key):
        return torch.as_tensor(
            real(root, ids, (root / f"{key}.txt").read_text()), device=device
        )

    train_x, val = part("train"), part("val")
    torch.manual_seed(9871)
    n, num = train_x.shape[:2]
    net = Texture().to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=0.001, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        opt, 0.0015, total_steps=args.steps, pct_start=0.07
    )
    tick = perf_counter()
    colors = torch.arange(n, device=device)
    pos = torch.arange(48, device=device)
    batch = n * 12
    bi = torch.arange(batch, device=device)[:, None, None]
    key = folder / "texture.safetensors"
    best = float("inf")
    meta = {
        "seed": 9871,
        "steps": args.steps,
        "faces": ids,
        "train": num,
        "val": val.shape[1],
        "parameters": sum(p.numel() for p in net.parameters()),
    }
    print(meta, flush=True)
    for step in range(1, args.steps + 1):
        # Two independent groups of three draws with replacement. A negative
        # always shows the same text as the positive, in another face.
        j = torch.randint(num, (12,), device=device)
        x = train_x[:, j].reshape(batch, 48, 48)
        d = torch.randint(3, (batch, 2), device=device)
        xx = pos[None, None, :] + d[:, 1, None, None]
        yy = pos[None, :, None] + d[:, 0, None, None]
        x = F.pad(x, (1, 1, 1, 1))[bi, yy, xx]
        left, right = average(net(x).reshape(n, 2, 2, 3, 64)).permute(2, 1, 0, 3)
        logits = (left @ right.transpose(1, 2)) * 32

        def ce(t):
            return F.cross_entropy(t.reshape(-1, n), colors.repeat(2))

        loss = 0.5 * (ce(logits) + ce(logits.transpose(1, 2)))
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        schedule.step()
        if step in (10, 100, args.steps) or step % 400 == 0:
            with torch.no_grad():
                # Use validation references only. All 16 actual probes remain unseen.
                h = encode(net, val)
                ref = average(h[:, :16])
                groups = (val.shape[1] - 16) // 3
                query = average(h[:, 16 : 16 + groups * 3].reshape(n, groups, 3, 64))
                scores = query.reshape(-1, 64) @ ref.T
                target = colors.repeat_interleave(groups)
                error = F.cross_entropy(scores * 32, target).item()
                pct = (scores.argmax(-1) == target).float().mean().item()
            print(
                step,
                round(perf_counter() - tick, 2),
                round(loss.item(), 5),
                round(error, 5),
                round(pct, 5),
                flush=True,
            )
            if error < best:
                best = error
                save_file(net.state_dict(), key)
                meta.update(
                    best_step=step, validation_ce=error, validation_accuracy=pct
                )
            (folder / "training.json").write_text(json.dumps(meta, indent=2) + "\n")


def metrics(scores):
    """Within genre only. Bit 0 indicates serif/sans, bit 1 weight, bit 2 source family."""
    n, m, _ = scores.shape
    ids = np.arange(n)
    truth = ids[:, None].repeat(m, axis=1)
    diff = ids[None, None, :] ^ truth[:, :, None]
    result = {}
    arrays = {}
    for name, bits in (("both", 1), ("family", 3), ("weight", 5)):
        eligible = np.where(diff & bits, -np.inf, scores)
        answer = np.argmax(eligible, axis=-1)
        hit = answer == truth
        actual = scores[ids, :, ids]
        margin = actual - np.max(np.where(diff == 0, -np.inf, eligible), axis=-1)
        conf = np.bincount((truth * n + answer).ravel(), minlength=n * n).reshape(n, n)
        result[name] = {
            "correct": int(hit.sum()),
            "n": hit.size,
            "averages": {
                s: round(float(hit[start:end].mean()), 6)
                for s, start, end in (("all", 0, n), ("noto", 0, 4), ("biz", 4, 8))
            },
            "confusion": conf.tolist(),
            "mean_margin": np.round(margin.astype(float).mean(1), 6).tolist(),
        }
        arrays[name] = hit.astype(float).mean(0)
    result["cos_distance"] = np.round((1 - actual).astype(float).mean(1), 6).tolist()
    arrays["cos_distance"] = (1 - actual).mean(0)
    return result, arrays


def edges(images):
    """Empty cells before/after ink on every scan line. Blank scan lines saturate."""
    dark = images >= 128
    valid = dark.any(-1)
    return tuple(
        np.where(valid, np.argmax(d, axis=-1), 48) for d in (dark, dark[..., ::-1])
    )


def seam(after, before):
    """Connect the three characters in a cycle. Mean of the closest quarter of scan lines."""
    width = after + np.roll(before, -1, axis=2)
    return np.partition(np.minimum(width, 24), 11, axis=-1)[..., :12].mean(-1) * (
        200 / 48
    )


def line_errors(x, reference):
    """Return paired errors for all drafts, and for mixed lines with one inserted glyph."""

    def tone_change(pixels):
        ink = pixels.mean((-1, -2)) / 2.55
        return np.roll(ink, -1, axis=2) - ink

    errors = {"ink_change": abs(tone_change(x) - tone_change(reference))}
    for name in ("horizontal", "vertical"):
        left, right = edges(x)
        l, r = edges(reference)
        real_gaps = seam(r, l)
        errors[name] = abs(seam(right, left) - real_gaps)
        # Each cyclic pair contributes once with the first character replaced
        # and once with the second. Both neighbours of every insertion count.
        errors[name + "_insert"] = (
            abs(seam(right, l) - real_gaps) + abs(seam(r, left) - real_gaps)
        ) * 0.5
        x = x.swapaxes(-1, -2)
        reference = reference.swapaxes(-1, -2)
    return {name: value.mean((0, 2)) for name, value in errors.items()}


@torch.no_grad()
def test(args):
    root, device = args.root, args.device
    folder = root / "texture"
    key = folder / "texture.safetensors"
    meta = json.loads((folder / "training.json").read_text())
    net = Texture().to(device)
    net.load_state_dict(load_file(key))
    net.eval()
    chars = evaluation_chars(root)
    text = root / "reader/queries.txt"
    if text.read_text() != chars or len(chars) % 3:
        raise ValueError("generate the 633-character reader test first")
    for split in ("train", "val"):
        if set((root / f"{split}.txt").read_text()).intersection(chars + PROBES):
            raise ValueError(
                "training or validation characters overlap the queries or probes"
            )
    ref = real(root, EVAL_FACES, PROBES)
    assert ref.shape[:2] == (8, len(PROBES)) and not set(PROBES).intersection(chars)
    prototypes = average(encode(net, torch.as_tensor(ref, device=device)))
    seed = 9871
    m = len(chars) // 3
    order = np.random.default_rng(seed).permutation(len(chars))
    out = {
        "training": meta,
        "sha256": digest(key),
        "probes": PROBES,
        "samples": digest(text),
        "faces": EVAL_FACES,
        "px": 48,
        "triples": m,
        "shuffle": seed,
        "generator": digest(ROOT / "presets/type-lab/optics.safetensors"),
        "inventory": digest(root / "jis.txt"),
    }
    truth = real(root, EVAL_FACES, chars)
    actual = truth[:, order].reshape(8, m, 3, 48, 48)
    methods = out["scores"] = {}
    arrays = {}
    for method in METHODS:
        if method == "real":
            x = truth
        else:
            images = []
            for face in EVAL_FACES:
                directory = root / "reader" / face / method
                with np.load(directory / "test.npz") as data:
                    if (
                        str(data["sha"]) != digest(directory / "proof.ttf")
                        or str(data["queries"]) != out["samples"]
                        or str(data["inventory"]) != out["inventory"]
                    ):
                        raise ValueError(f"regenerate reader test for {directory}")
                    images.append(data["x"][0])
            x = np.stack(images)
        assert x.shape == (8, len(chars), 48, 48)
        x = x[:, order]
        queries = encode(net, torch.as_tensor(x, device=device))
        groups = average(queries.reshape(8, m, 3, -1))
        scores = groups @ prototypes.T
        methods[method], arrays[method] = metrics(scores.cpu().numpy())
        rhythm = line_errors(x.reshape(actual.shape), actual)
        arrays[method].update(rhythm)
        methods[method]["line_mae"] = {
            k: round(float(v.mean()), 6) for k, v in rhythm.items()
        }
        print(
            method,
            {k: round(float(v.mean()), 6) for k, v in arrays[method].items()},
            flush=True,
        )
    # Preserve paired text and all faces within each resampling block.
    idx = np.random.default_rng(2317).integers(0, m, size=(5000, m))
    boot = out["paired_flow_minus_sampled"] = {}
    for k, values in arrays["flow"].items():
        diff = values - arrays["sampled"][k]
        boot[k] = [
            round(float(x), 6)
            for x in (diff.mean(), *np.quantile(diff[idx].mean(-1), [0.025, 0.975]))
        ]
    print(boot)
    (folder / "results.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--steps", type=int, default=6000)
    p.add_argument("--test", action="store_true")
    opts = p.parse_args()
    if opts.device == "cpu":
        torch.set_num_threads(5)
    (test if opts.test else train)(opts)

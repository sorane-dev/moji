"""Fit the free ink field. Font styles are inferred only from disjoint probes."""

import argparse
import copy
import json
from pathlib import Path
import time

import numpy as np
import torch
from cool import pace
from PIL import Image

from blocks import ema_update, save_weights, seed_all
from press import Press, Space, rasters, field_loss
from print_data import REF, KREF, KTRAIN, KVAL, coverage, matrix, indices
from sources import CHARS, FACES, ROOT


def retina(root, name, n):
    return np.array(matrix(root, name)[:n])


def validation(root, names, anchors, refs, style, rng):
    # Each face supplies the same order of characters, except for missing glyphs.
    q = indices(CHARS["val"])
    ids = np.r_[rng.choice(q, 125, replace=False), indices(KVAL)]
    use = coverage(root, names)[:, ids]
    rows = []
    for i, f in enumerate(names):
        present = ids[use[i]]
        yy = matrix(root, f)[present].copy()
        xx = anchors[present].copy()
        rows.append((xx, np.tile(style.encode(retina(root, f, refs)), (len(xx), 1)), yy))
    return tuple(torch.from_numpy(np.concatenate(v)) for v in zip(*rows))


def iou(pred, true):
    a = pred > 0
    b = true[..., 0] >= 128
    return (a & b).sum((-1, -2)) / (a | b).sum((-1, -2)).clamp_min(1)


@torch.inference_mode()
def check(net, batches, device, batch, out):
    x, styles, y = batches
    score = []
    images = []
    for j in range(0, len(x), batch):
        xx = x[j : j + batch].to(device)
        yy = y[j : j + batch].to(device)
        s = styles[j : j + batch].to(device)
        pred, guide, _ = net(rasters(xx), s)
        score.append(
            torch.stack(
                [
                    iou(pred, yy),
                    iou(guide, yy),
                    iou(xx[:, 0, ..., 0].float() - 127, yy),
                    iou(xx[:, 1, ..., 0].float() - 127, yy),
                ],
                -1,
            )
            .cpu()
            .numpy()
        )
        pace(device)
        images.append(np.clip(0.5 + pred.cpu().numpy(), 0, 1))
    a = np.concatenate(images)
    rows = []
    # At least one kana and one kanji per style in this preview.
    starts = np.nonzero(np.any(styles[1:].numpy() != styles[:-1].numpy(), axis=-1))[0] + 1
    for stop in [*starts, len(a)]:
        ids = [stop - 23, stop - 19, stop - 17, stop - 15, stop - 11, stop - 6, stop - 2]
        rows.append(np.hstack(a[ids]))
        rows.append(np.hstack(y.numpy()[ids, ..., 0]) / 255)
    Image.fromarray(np.rint((1 - np.vstack(rows)) * 255).astype("uint8")).save(out)
    scores = np.concatenate(score)
    return dict(zip(["query", "guide", "sans", "serif"], map(float, scores.mean(0))))


def train(a):
    dev = a.device
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    d = a.out or a.root / "press"
    d.mkdir(exist_ok=True, parents=True)
    faces = FACES["train"]
    nc = len(REF + KREF) if a.with_kana else len(REF)
    print("reading reference charts", flush=True)
    refs = [retina(a.root, f, nc) for f in faces]
    space = Space.fit(refs, a.dim)
    space.save(d / "space.npz")
    sty = torch.from_numpy(np.stack([space.encode(r) for r in refs])).to(dev)
    full = np.stack([matrix(a.root, f) for f in FACES["content"]], axis=1)
    assert coverage(a.root, FACES["content"]).all()
    val = validation(a.root, FACES["val"], full, nc, space, rng)
    train_chars = CHARS["train"] + KTRAIN
    ids = indices(train_chars)
    yy = np.empty((len(faces), len(ids), 128, 128, 2), np.uint8)
    for j, f in enumerate(faces):
        yy[j] = matrix(a.root, f)[ids]
        if j % 10 == 0:
            print("loaded", j, flush=True)
    xx = torch.from_numpy(full[ids]).to(dev)
    del full
    allowed = coverage(a.root, faces)[:, ids]
    paired = int(allowed.sum())
    cfg = {
        "d": a.d,
        "dim": a.dim,
        "k": nc,
        "seed": a.seed,
        "steps": a.steps,
        "lr": a.lr,
        "batch": a.batch,
        "train": faces,
        "pairs": paired,
        "n_chars": len(train_chars),
        "validation": len(val[0]),
        "ref": (REF + KREF)[:nc],
        "kana_query_weight": a.kana,
        "style_noise": a.style_noise,
        "device": torch.cuda.get_device_name() if dev == "cuda" else "cpu",
        "torch": torch.__version__,
    }
    # Draw face-character pairs; balance styles and include a fraction of kana.
    weights = 1 / allowed.sum(1)[:, None] * allowed
    weights[:, len(CHARS["train"]) :] *= a.kana
    pos = rng.choice(weights.size, size=(a.steps, a.batch), p=weights.ravel() / weights.sum())
    ii, jj = np.unravel_index(pos, weights.shape)
    labels = torch.from_numpy(ii).to(dev)
    cc = torch.from_numpy(jj).to(dev)
    if a.resident:
        y = torch.from_numpy(yy).to(dev)
    else:
        y = torch.from_numpy(yy)
    del yy
    model = Press(a.dim, a.d).to(dev)
    cfg["parameters"] = sum(p.numel() for p in model.parameters())
    (d / "config.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False))
    print("pairs", paired, "params", cfg["parameters"], flush=True)
    if a.init:
        model.load_state_dict(torch.load(a.init, map_location=dev, weights_only=True)["ema"])
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    opt = torch.optim.AdamW(
        model.parameters(), lr=a.lr, betas=(0.9, 0.98), weight_decay=0.020, foreach=True
    )
    best = 0.0
    start = 0
    if a.resume:
        state = torch.load(d / "resume.pt", map_location=dev, weights_only=True)
        model.load_state_dict(state["model"])
        ema.load_state_dict(state["ema"])
        opt.load_state_dict(state["opt"])
        best = state["best"]
        start = state["step"]
        torch.set_rng_state(state["rng"].cpu())
        if dev == "cuda":
            torch.cuda.set_rng_state(state["gpu"].cpu())
    clock = t0 = time.time()
    sumloss = torch.zeros((), device=dev)
    n = 0
    for j in range(start, a.steps):
        k = j + 1
        f, g = labels[j], cc[j]
        y0 = y[f, g] if a.resident else y[ii[j], jj[j]].to(dev)
        s = sty[f]
        s = s + a.style_noise * torch.randn_like(s)
        lr = float(
            a.lr
            * min(1, k / min(700, a.steps // 6 + 1))
            * (0.125 + 0.875 * np.cos(k / a.steps * np.pi / 2) ** 2)
        )
        for group in opt.param_groups:
            group["lr"] = lr
        opt.zero_grad(set_to_none=True)
        output = model(rasters(xx[g]), s)
        loss = field_loss(output, y0)
        loss.backward()
        norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if k % 4 == 0 or k <= 10:
            ema_update(ema, model, min(0.99, 1 - 4 / (k + 4) ** 0.78))
        pace(dev)
        n += 1
        sumloss += loss.detach()
        if k in (1, 10, 50, 200) or k % a.report == 0 or k % a.check == 0 or k == a.steps:
            avg = sumloss.item() / n
            if not np.isfinite(avg):
                raise ValueError("loss diverged")
            print(
                f"{k:6d}  loss {avg:.5f} norm {norm.item():.3f} lr {lr:.6f} {(time.time() - clock) * 1000 / n:.1f}ms elapsed {time.time() - t0:.0f}s",
                flush=True,
            )
            n = 0
            sumloss.zero_()
            if k % a.check == 0 or k == a.steps:
                metrics = check(ema, val, dev, a.batch, d / f"validation-{k}.png")
                print("val", metrics)
                metrics["step"] = k
                metrics["peak_mib"] = (
                    round(torch.cuda.max_memory_allocated() / 2**20) if dev == "cuda" else 0
                )
                metrics["sec"] = round(time.time() - t0, 2)
                with (d / "history.jsonl").open("a") as f:
                    print(json.dumps(metrics), file=f)
                if metrics["query"] > best:
                    save_weights(ema, d)
                    (d / "best.json").write_text(json.dumps(metrics))
                    best = metrics["query"]
                if k % a.check == 0 or k == a.steps:
                    file = d / "tmp.pt"
                    torch.save(
                        dict(
                            step=k,
                            model=model.state_dict(),
                            ema=ema.state_dict(),
                            opt=opt.state_dict(),
                            best=best,
                            rng=torch.get_rng_state(),
                            gpu=torch.cuda.get_rng_state() if dev == "cuda" else None,
                        ),
                        file,
                    )
                    file.replace(d / "resume.pt")
            clock = time.time()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--batch", type=int, default=40)
    p.add_argument("--d", type=int, default=64)
    p.add_argument("--dim", type=int, default=20)
    p.add_argument("--lr", type=float, default=0.00043)
    p.add_argument("--steps", type=int, default=30000)
    p.add_argument("--report", type=int, default=250)
    p.add_argument("--check", type=int, default=1000)
    p.add_argument("--style-noise", type=float, default=0.05)
    p.add_argument("--kana", type=float, default=7.0)
    p.add_argument("--seed", type=int, default=121403)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--init", type=Path)
    p.add_argument("--resident", action="store_true")
    p.add_argument("--with-kana", action="store_true")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    train(p.parse_args())

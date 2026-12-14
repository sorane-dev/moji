"""Train a fresh model using label and optional book. Validation by book."""

import argparse
import copy
import json
import time
from pathlib import Path
import numpy as np
import torch
from cool import pace
from PIL import Image

from archive import ROOT, dataset
from blocks import seed_all, save_weights, ema_update
from kuzu import Scribe, loss, sample, load_scribe


def train(a):
    seed_all(a.seed)
    dev = a.device
    previous = None
    joining = a.planned and a.two
    if a.two or a.planned:
        init = a.init or a.root / ("pair" if joining else "scribe")
        previous, old = load_scribe(init, dev)
        a.d = old["d"]
    place = a.out or a.root / (
        "joining" if joining else "pair" if a.two else "modes" if a.planned else "scribe"
    )
    place.mkdir(exist_ok=True, parents=True)
    data = dataset(a.root, a.two, "train", old["classes"] if a.two else None, a.min_samples)
    codes = data["classes"]
    y, b = [torch.from_numpy(data[k]).to(dev) for k in ["y", "b"]]
    x = torch.from_numpy(data.pop("x")).to(dev)
    c, freq = np.unique(data["y"][:, 0], return_counts=True)
    val = dataset(a.root, a.two, "val", codes)
    vi = np.random.default_rng(a.seed).permutation(len(val["x"]))[: a.batch * 16]
    vx, vy = [torch.from_numpy(val[k][vi]).to(dev) for k in ["x", "y"]]
    vb = vy[:, 0] * 0
    if joining:
        from pair_modes import train_charts, leave_out, JoinBank

        sketch = train_charts(place, dev, data)
        bank = JoinBank(place)
        vchart, vsign = map(
            lambda t: torch.tensor(t, device=dev), bank.nearest(val["y"][vi], val["x"][vi])
        )
    elif a.planned:
        from modes import train_charts, leave_out, Bank, shrink

        sketch = train_charts(place, dev, data)
        bank = Bank(place)
        # Validation monitors velocity loss given nearest training layout.
        # Generation samples layouts without ever looking at the requested image.
        small = shrink(val["x"][vi])
        idx = []
        for label, v in zip(val["y"][vi, 0], small):
            where = np.flatnonzero(bank.cls == label)
            idx.append(where[((bank.avg[where] - v) ** 2).sum((1, 2)).argmin()])
        vchart = torch.tensor(bank.avg[idx], device=dev)
    model = Scribe(len(codes), len(data["books"]), a.d, a.planned, joining).to(dev)
    if previous is not None:
        assert list(old["books"]) == list(data["books"])
        model.load_state_dict(previous.state_dict(), strict=not a.planned)
    if joining:
        single, scfg = load_scribe(a.root / "modes", dev)
        assert scfg["classes"] == codes
        model.plan.load_state_dict(single.plan.state_dict())
        del single
    ema = copy.deepcopy(model).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        model.parameters(), lr=a.lr, betas=(0.9, 0.97), weight_decay=0.012, foreach=True
    )
    cfg = dict(
        classes=codes,
        books=data["books"],
        train_books=[data["books"][i - 1] for i in np.unique(data["b"])],
        seed=a.seed,
        d=a.d,
        count=len(x),
        split=data["key"],
        steps=a.steps,
        batch=a.batch,
        lr=a.lr,
        architecture="Scribe",
        two=a.two,
        planned=a.planned,
        joining=joining,
        init=old["split"] if previous is not None else None,
        parameters=sum(p.numel() for p in model.parameters()),
        device=torch.cuda.get_device_name() if dev == "cuda" else "cpu",
        torch=torch.__version__,
    )
    (place / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1))
    print(
        "n",
        len(x),
        "val",
        len(val["x"]),
        "classes",
        len(codes),
        "books",
        len(cfg["train_books"]),
        "params",
        cfg["parameters"],
        flush=True,
    )
    print("".join(map(chr, codes))[:240])
    del val
    # Pre-sample with a square-root style class rebalance. Same schedule on CPU/GPU.
    rng = np.random.default_rng(a.seed + 1)
    hist = np.bincount(data["y"][:, 0])
    w = hist[data["y"][:, 0]].astype("float64") ** -0.55
    if a.two:
        w *= np.bincount(data["y"][:, 1])[data["y"][:, 1]].astype("float64") ** -0.28
    indices = torch.from_numpy(rng.choice(len(x), size=(a.steps, a.batch), p=w / w.sum())).to(dev)
    best = 1e9
    start = 0
    if a.resume:
        state = torch.load(place / "resume.pt", map_location=dev, weights_only=True)
        assert state["key"] == data["key"]
        model.load_state_dict(state["model"])
        ema.load_state_dict(state["ema"])
        opt.load_state_dict(state["opt"])
        start = state["step"]
        best = state["best"]
        torch.set_rng_state(state["cpu"].cpu())
        if dev == "cuda":
            torch.cuda.set_rng_state(state["gpu"].cpu())
    probes = (
        ["かな", "にて", "なる", "なり", "のた", "ひと", "申す", "あり"]
        if a.two
        else list("あいかてのなはる子人心月")
    )
    tests = [
        [codes.index(ord(ch)) + 1 for ch in test]
        for test in probes
        if all(ord(ch) in codes for ch in test)
    ]
    t0 = time.time()
    now = t0
    total = torch.zeros((), device=dev)
    nr = 0
    for i in range(start + 1, a.steps + 1):
        ix = indices[i - 1]
        warmup = min(900, a.steps // 8 + 1)
        step_lr = (
            a.lr * min(1, i / warmup) * (0.25 + 0.75 * np.cos(min(1, i / a.steps) * np.pi / 2) ** 2)
        )
        for g in opt.param_groups:
            g["lr"] = float(step_lr)
        opt.zero_grad(set_to_none=True)
        imgs = x[ix]
        chart, contact = None, None
        if a.planned:
            if joining:
                chart, contact = leave_out(sketch, ix, imgs)
            else:
                chart = leave_out(sketch, ix, imgs)
        train_loss = loss(model, imgs, y[ix], b[ix], chart=chart, contact=contact)
        train_loss.backward()
        norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        pace(dev)
        total += train_loss.detach()
        nr += 1
        if i % 4 == 0 or i < 10:
            ema_update(ema, model, min(0.996, 1 - 4 / (i + 4) ** 0.86))
        if i in (1, 10, 50, 200) or i % a.report == 0 or i % a.check == 0 or i == a.steps:
            avg = total.item() / nr
            print(
                f"{i:6d}  loss {avg:.5f} norm {norm.item():.3f} lr {step_lr:.6f} {(time.time() - now) * 1000 / nr:.1f}ms elapsed {time.time() - t0:.0f}s",
                flush=True,
            )
            if not np.isfinite(avg):
                raise ValueError("training diverged")
            total.zero_()
            nr = 0
            if i % a.check == 0 or i == a.steps:
                stream = torch.Generator(device=dev).manual_seed(341)
                with torch.inference_mode():
                    losses = []
                    for j in range(0, len(vx), a.batch):
                        losses.append(
                            loss(
                                ema,
                                vx[j : j + a.batch],
                                vy[j : j + a.batch],
                                vb[j : j + a.batch],
                                False,
                                stream,
                                vchart[j : j + a.batch] if a.planned else None,
                                vsign[j : j + a.batch] if joining else None,
                            ).item()
                        )
                        pace(dev)
                    score = sum(losses) / len(losses)
                    print("validation", round(score, 6), flush=True)
                    peak = round(torch.cuda.max_memory_allocated() / 2**20) if dev == "cuda" else 0
                    outcome = dict(
                        step=i,
                        validation=score,
                        train=avg,
                        sec=round(time.time() - t0, 2),
                        peak=peak,
                    )
                    if score < best:
                        save_weights(ema, place)
                        best = score
                        (place / "best.json").write_text(json.dumps(outcome))
                    with (place / "history.jsonl").open("a") as f:
                        print(json.dumps(outcome), file=f)
                    if tests:
                        reps = 5
                        t = [q for q in tests for _ in range(reps)]
                        signs = None
                        if joining:
                            hints = [bank.lookup(row, j, contact=j % 2) for j, row in enumerate(t)]
                            plans = np.stack([v[0] for v in hints])
                            signs = [v[1] for v in hints]
                        else:
                            plans = (
                                np.stack([bank.lookup(row[0], j)[0] for j, row in enumerate(t)])
                                if a.planned
                                else None
                            )
                        img = sample(
                            ema,
                            t,
                            [0] * len(t),
                            range(len(t)),
                            steps=15,
                            guide=1.65 if a.planned else 1.85,
                            charts=plans,
                            contact=signs,
                        )
                        h, w = img.shape[1:]
                        canvas = (
                            255
                            - img.reshape(len(tests), reps, h, w)
                            .transpose(1, 2, 0, 3)
                            .reshape(h * reps, -1)
                            * 255
                        ).astype("uint8")
                        Image.fromarray(canvas).save(place / f"step-{i}.png")
                if i % (a.check * 2) == 0 or i == a.steps:
                    save_weights(ema, place, "last")
                    temp = place / "resume.tmp"
                    torch.save(
                        dict(
                            step=i,
                            model=model.state_dict(),
                            ema=ema.state_dict(),
                            opt=opt.state_dict(),
                            best=best,
                            cpu=torch.get_rng_state(),
                            gpu=torch.cuda.get_rng_state() if dev == "cuda" else None,
                            key=data["key"],
                        ),
                        temp,
                    )
                    temp.replace(place / "resume.pt")
            now = time.time()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--planned", action="store_true")
    p.add_argument("--two", action="store_true")
    p.add_argument("--init", type=Path)
    p.add_argument("--d", type=int, default=64)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--steps", type=int, default=36000)
    p.add_argument("--check", type=int, default=1500)
    p.add_argument("--report", type=int, default=250)
    p.add_argument("--batch", type=int, default=80)
    p.add_argument("--min-samples", type=int, default=140)
    p.add_argument("--lr", type=float, default=0.00044)
    p.add_argument("--seed", type=int, default=121401)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    train(p.parse_args())


if __name__ == "__main__":
    main()

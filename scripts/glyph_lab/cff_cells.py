"""Learn a 1000-unit CFF observation model on Noto Serif and Sans.

Warm-start with a frozen MJ predictor. All transformations after training see
only pixels. Training and validation share neither radicals nor codepoints.
No synthetic phase shifts: a 512 pixel shift is fractional on a 1000 em.
"""

import argparse
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import freetype as ft
import numpy as np
import torch
from cell_data import BLOCK, COLUMNS, FINE, blocks, select
from cell_net import Integral, groups, objective, path_for, predict, score, tensor
from cell_net import load as import_mj
from comparison import read
from critical import sensitive, windows
from metrics import save_json
from natural import FAMILIES
from phase import record
from prepare import digest, split
from scale_data import teach

SIDE = 512
UNITS = 1000
SEED = 141724
TRAIN = 8192
BAND = 14
CAP = 30
WIDTH = 40
STYLES = ("mincho", "gothic")


def rows_for(root, part):
    if part not in ("train", "validation"):
        raise ValueError("reserved split")
    p = root / "noto" / part / "manifest.json"
    desc = read(p)
    rows = desc["rows"]
    if (
        len(rows) != {"train": 16384, "validation": 224}[part]
        or len({x["codepoint"] for x in rows}) != len(rows)
        or any(split(x["radical"]) != part for x in rows)
        or any(desc["sources"][str(v)] != digest(v) for v in FAMILIES["noto"])
    ):
        raise ValueError("changed Noto data")
    return rows[:TRAIN], digest(p)


def config(root, s):
    return {
        "family": "noto",
        "units": UNITS,
        "side": SIDE,
        "size": s,
        "seed": SEED,
        "train": TRAIN,
        "styles": list(STYLES),
        "block": BLOCK,
        "band": BAND,
        "limit": CAP,
        "base": digest(path_for(root, s, SEED, SIDE)),
        "ft": list(ft.version()),
        "source": {k: rows_for(root, k)[1] for k in ("train", "validation")},
    }


def path(root, s):
    return root / "cff" / str(s) / "net.npz"


def make(root, part, s):
    start = monotonic()
    rows, _ = rows_for(root, part)
    rng = np.random.default_rng(SEED + s)
    sites = []
    dest = path(root, s).parent / part
    dest.mkdir(parents=True, exist_ok=False)
    with (dest / "features").open("xb") as f:
        for style, p in zip(STYLES, FAMILIES["noto"], strict=True):
            face = ft.Face(str(p), index=0)
            if face.units_per_EM != UNITS:
                raise ValueError("incompatible grid")
            for i in range(0, len(rows), BLOCK):
                gids = [
                    face.get_char_index(x["codepoint"]) for x in rows[i : i + BLOCK]
                ]
                if not all(gids):
                    raise ValueError("missing glyph")
                source = SimpleNamespace(face=face, gids=gids)
                raw = teach(source, SIDE)
                _, idx = (
                    select(raw, s, BAND, CAP, rng)
                    if part == "train"
                    else select(raw, s, 16)
                )
                if not len(idx[0]):
                    continue
                target = teach(source, s)
                values = []
                for x, count, base in blocks(raw, s, idx, units=UNITS):
                    x.tofile(f)
                    values.append(np.column_stack((count, base)))
                sites.append(
                    np.column_stack(
                        (
                            np.concatenate(values),
                            target[idx],
                            sensitive(windows(target, idx)),
                        )
                    ).astype(np.float32)
                )
                if not (i + len(gids)) % 2048 or i + len(gids) == len(rows):
                    print(
                        part,
                        style,
                        s,
                        i + len(gids),
                        round(monotonic() - start, 1),
                        flush=True,
                    )
    a = np.concatenate(sites)
    np.save(dest / "sites.npy", a, allow_pickle=False)
    save_json(
        dest / "manifest.json",
        {
            "config": config(root, s),
            "part": part,
            "sites": len(a),
            "x": digest(dest / "features"),
            "y": digest(dest / "sites.npy"),
        },
    )


def samples(root, s, part):
    base = path(root, s).parent / part
    info = read(base / "manifest.json")
    if (
        info["part"] != part
        or info["config"] != config(root, s)
        or info["x"] != digest(base / "features")
        or info["y"] != digest(base / "sites.npy")
    ):
        raise ValueError("changed training observations")
    x = np.memmap(base / "features", mode="c", dtype=np.float16).reshape(-1, COLUMNS)
    y = np.load(base / "sites.npy", allow_pickle=False)
    return list(groups(x, y)), y


def load(root, s):
    p = path(root, s)
    meta = read(p.with_suffix(".json"))
    cfg = meta["config"]
    if (
        meta["model"] != digest(p)
        or cfg["size"] != s
        or cfg["units"] != UNITS
        or cfg["side"] != SIDE
        or cfg["ft"] != list(ft.version())
    ):
        raise ValueError("inconsistent CFF predictor")
    net = Integral(s, WIDTH, SIDE)
    with np.load(p, allow_pickle=False) as z:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in z.items()})
    return net.eval()


def train(root, s, epochs):
    p = path(root, s)
    if p.exists():
        raise FileExistsError(p)
    start = monotonic()
    torch.manual_seed(SEED + s)
    net = import_mj(root, s, SEED, SIDE)
    if net.local[0].out_features != WIDTH:
        raise ValueError("unexpected MJ architecture")
    batches, _ = samples(root, s, "train")
    val, y = samples(root, s, "validation")
    opt = torch.optim.AdamW(net.parameters(), lr=0.0015, weight_decay=0.002)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00008)
    logs = []
    best = float("inf")
    for epoch in range(epochs + 1):
        if epoch:
            net.train()
            for j in torch.randperm(len(batches)):
                x, owner, target = tensor(batches[j])
                z = net(x, owner, target[:, 1] - 128)
                loss = objective(target, z)
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(
                    net.parameters(), 2.0, error_if_nonfinite=True
                )
                opt.step()
            schedule.step()
        stat = score(y, predict(net.eval(), val))
        logs.append({"epoch": epoch, "seconds": round(monotonic() - start, 1), **stat})
        if stat["grade"] < best:
            best = stat["grade"]
            chosen = epoch
            record(p, net)
        print(
            s,
            epoch,
            logs[-1]["seconds"],
            stat["errors"],
            stat["critical"],
            round(stat["mae"], 4),
            round(stat["grade"], 6),
            flush=True,
        )
    save_json(
        p.with_suffix(".json"),
        {
            "config": config(root, s),
            "model": digest(p),
            "epoch": chosen,
            "history": logs,
            "torch": str(torch.__version__),
        },
    )
    result = score(y, predict(load(root, s), val))
    if any(result[k] != logs[chosen][k] for k in result):
        raise ValueError("checkpoint mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("sizes", nargs="+", type=int, choices=FINE)
    parser.add_argument("--epochs", type=int, default=16)
    args = parser.parse_args()
    torch.set_num_threads(1)
    for size in args.sizes:
        for part in ("validation", "train"):
            if not (path(args.root, size).parent / part / "manifest.json").exists():
                make(args.root, part, size)
        train(args.root, size, args.epochs)

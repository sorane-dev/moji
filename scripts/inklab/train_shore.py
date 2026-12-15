"""Train and calibrate contacts across typefaces held out as groups."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic
import torch
from torch.nn import functional as F
import numpy as np

from blocks import save_weights
from cut_design import SETS, family
from print_data import REF
from sources import ROOT, hash_of
from shore_data import revision
from shore_model import clearance, Contact


def load(root, split):
    data = []
    names = []
    inputs = {}
    for g in SETS[split]:
        p = root / "shore-data" / (g + ".npz")
        inputs[g] = hash_of(p)
        with np.load(p) as t:
            assert json.loads(str(t["stamp"]))["code"] == revision()
            assert str(t["chars"]).startswith(REF)
            assert t["keys"].tolist() == family(g)[1:]
            x, y, h, index, s, labels = (t[k] for k in ("x", "y", "h", "index", "style", "touch"))
            for j, key in enumerate(t["keys"]):
                # Never mix support samples into the training examples.
                use = (labels[:, j] >= 0) & (index >= len(REF))
                cond = np.broadcast_to(s[j], (int(use.sum()), len(s[j])))
                data.append(
                    (
                        x[use],
                        y[use],
                        h[use],
                        cond,
                        labels[use, j].astype(np.float32),
                        np.full(use.sum(), len(names)),
                    )
                )
                names.append(str(key))
    return [torch.from_numpy(np.concatenate(t)) for t in zip(*data, strict=True)], names, inputs


@torch.inference_mode()
def assess(net, valid, names):
    *args, goal, ix = valid
    pred = torch.cat([net(*values) for values in zip(*(t.split(1024) for t in args), strict=True)])
    a, b = clearance(args[1], args[3])
    methods = [0.7 - a.amin(1), 0.7 - b.amin(1), pred]

    def scores(z):
        error = F.binary_cross_entropy_with_logits(z, goal, reduction="none")
        brier = (z.sigmoid() - goal) ** 2
        wrong = ((z >= 0) != (goal > 0)).float()
        v = torch.stack([error, brier, wrong], 1)
        rows = {k: v[ix == j].mean(0).tolist() for j, k in enumerate(names)}
        return dict(faces=rows, mean=np.mean(list(rows.values()), 0).tolist())

    return {k: scores(q) for k, q in zip(("brush", "miter", "learn"), methods, strict=True)}


def train(o):
    torch.set_num_threads(1)
    torch.manual_seed(o.seed)
    root = o.root
    out = o.out or root / ("shore-blind" if o.blind else "shore-model")
    out.mkdir(exist_ok=True)
    data, names, catalog = load(root, "train")
    valid, labels, corpus = load(root, "val")
    cfg = dict(d=o.hidden, blind=o.blind)
    net = Contact(**cfg)
    report = dict(
        seed=o.seed,
        epochs=o.epochs,
        batch=o.batch,
        lr=o.lr,
        model=cfg,
        n=sum(p.numel() for p in net.parameters()),
        training=catalog,
        validation=corpus,
        contacts=[len(data[0]), len(valid[0])],
        scores=["cross_entropy", "brier", "classification_error"],
    )
    (out / "config.json").write_text(json.dumps(report, indent=1) + "\n")
    print(report["contacts"], report["n"], flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=o.lr)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, o.epochs, eta_min=o.lr * 0.1)
    t = monotonic()
    track = float("inf")
    *args, truth, index = data
    weights = (len(index) / len(names)) / torch.bincount(index)[index].float()
    with (out / "history.jsonl").open("w") as f:
        for ep in range(o.epochs):
            net.train()
            for batch in torch.randperm(len(truth)).split(o.batch):
                z = net(*[k[batch] for k in args])
                loss = F.binary_cross_entropy_with_logits(z, truth[batch], weight=weights[batch])
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0, error_if_nonfinite=True)
                opt.step()
            schedule.step()
            net.eval()
            record = assess(net, valid, labels)
            record["epoch"] = ep + 1
            score = record["learn"]["mean"][0]
            if score < track:
                track = score
                save_weights(net, out)
                (out / "best.json").write_text(json.dumps(record, indent=1) + "\n")
            f.write(json.dumps(record) + "\n")
            f.flush()
            print(
                ep + 1,
                *[round(z, 5) for z in record["learn"]["mean"]],
                round(monotonic() - t, 1),
                flush=True,
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--hidden", type=int, default=48)
    p.add_argument("--epochs", type=int, default=18)
    p.add_argument("--batch", type=int, default=448)
    p.add_argument("--seed", type=int, default=440162)
    p.add_argument("--lr", type=float, default=0.0022)
    p.add_argument("--blind", action="store_true")
    train(p.parse_args())

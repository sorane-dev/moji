"""Batched fragments; query references are kept outside the tensors."""

from time import monotonic
import numpy as np
import torch

from cool import pace
from cut_motion import positive_links, outline_info
from cut_samples import bucket
from elastic_curves import render
from pieces_data import STYLES
from solo_data import load, stats
from tree_data import Corpus


class Examples:
    def __init__(self, root, style, part, dev, labels=False):
        f, self.note = load(root, style, part)
        self.f = f
        self.dev = dev
        self.labels = labels
        self.style = style
        self.part = part
        self.size = f["count"][:, 3]
        self.ptr = np.r_[0, self.size.cumsum()]
        self.index = f["count"][:, 0]
        self.groups = [np.flatnonzero(self.index == i) for i in range(len(f["ids"]))]
        self.names = str(f["chars"])
        self.mass = 1 / np.bincount(self.index)[self.index] ** 0.66
        self.mass = self.mass / self.mass.sum()
        self.tensor = {}
        for key in ("x", "geo", "adj", "view", "box", "local", "hint", "summary"):
            self.tensor[key] = torch.as_tensor(f[key], device=dev)
        self.tensor["adj"] = self.tensor["adj"].long()
        if labels:
            assert part in ("train", "val")
            target = self.goal(root)
            boxes = np.stack([stats(im)[0] for im in target[..., 0]])
            self.tensor["rect"] = torch.as_tensor(boxes, device=dev)
            self.tensor["goal"] = torch.as_tensor(target, device=dev)
        pace(dev)

    def goal(self, root):
        data = Corpus(root)
        assert self.note["corpus"] == data.version
        assert self.names == "".join(data.rows[self.part][i][0] for i in self.f["ids"])
        return data.ink(self.part)[self.f["ids"], STYLES.index(self.style)]

    def item(self, i):
        return {
            k: self.f[k][self.ptr[i] : self.ptr[i + 1]] for k in ("x", "geo", "adj", "view", "base")
        }

    def batch(self, pick, visible):
        x = self.tensor
        width = bucket(self.size[pick].max())
        pos = np.arange(width)
        valid = pos < self.size[pick, None]
        rows = self.ptr[pick, None] + np.minimum(self.size[pick, None] - 1, pos)

        def arg(z):
            return torch.as_tensor(z, device=self.dev)

        t = arg(rows)
        q = arg(pick)
        v = arg(self.index[pick])
        g = (
            x["x"][t],
            x["geo"][t].float(),
            x["adj"][t],
            arg(valid),
            x["view"][t],
            x["box"][q],
            x["local"][q],
            x["hint"][v],
            x["summary"][v],
            arg(visible),
        )
        return g, (x["goal"][v], x["rect"][v]) if self.labels else None

    def training(self, rng, batch, hidden):
        select = rng.choice(len(self.mass), batch, replace=True, p=self.mass)
        task, target = self.batch(select, rng.random(batch) > hidden)
        if getattr(self, "rays", None) is not None:
            pos = np.arange(task[0].size(1))
            rows = self.ptr[select, None] + np.minimum(self.size[select, None] - 1, pos)
            constraints = self.rays.select(
                torch.as_tensor(rows, device=self.dev), torch.as_tensor(select, device=self.dev)
            )
            return task, (*target, constraints)
        return task, target

    def solve(self, i, base, step):
        row = self.item(i)
        n = len(row["x"])
        x = base[:n].astype(float)
        move = positive_links(x, row["adj"][:, 1], step[:n])
        return np.rint((x + move) / 0.128) * 0.128

    @torch.inference_mode()
    def predict(self, model, blind=False, limit=0):
        raw = {}
        todo = np.concatenate(self.groups[: limit or None])
        seq = todo[np.argsort(self.size[todo])]
        for k in range(0, len(seq), 40):
            pick = seq[k : k + 40]
            g, _ = self.batch(pick, np.full(len(pick), not blind))
            out = model(*g)
            pace(self.dev)
            a, b, c = (out[name].cpu().numpy() for name in ("base", "step", "cost"))
            for j, i in enumerate(pick):
                n = self.size[i]
                raw[i] = (a[j, :n].copy(), b[j, :n].copy(), c[j])
        return raw

    def validate(self, net, target, limit, blind):
        from structure import spatial

        raw = self.predict(net, blind, limit)
        rows = []
        for j, choices in enumerate(self.groups[: limit or None]):
            if not len(choices):
                continue
            i = min(choices, key=lambda x: raw[x][2] @ [1.0, 0.6])
            x = self.solve(i, *raw[i][:2])
            image = render(x, *outline_info(self.item(i)))
            a = image >= 128
            b = target[j] >= 128
            rows.append(
                (
                    (a & b).sum() / max(1, (a | b).sum()),
                    spatial(a, b)["gap_error"],
                    abs(image.mean() - target[j].mean()) * (100 / 255),
                )
            )
        return np.asarray(rows)


class Study:
    def __init__(self, root, dev):
        t = monotonic()
        self.train = [Examples(root, k, "train", dev, True) for k in STYLES]
        self.val = [Examples(root, k, "val", dev) for k in STYLES]
        self.target = [v.goal(root)[..., 0] for v in self.val]
        self.sources = [v.note for v in self.train + self.val]
        print(
            "training",
            [(k.style, len(k.groups), len(k.size)) for k in self.train],
            "loaded",
            round(monotonic() - t, 1),
            flush=True,
        )

    def validate(self, net, limit):
        metrics = {}
        for v, goal in zip(self.val, self.target, strict=True):
            for blind in (False, True):
                scores = v.validate(net, goal, limit, blind)
                metrics[v.style + ("_blind" if blind else "")] = scores.mean(0).tolist()
        mean = np.mean(list(metrics.values()), 0)
        score = mean @ [1.0, -0.11, -0.006]
        return dict(
            iou=float(mean[0]),
            gap=float(mean[1]),
            area=float(mean[2]),
            score=float(score),
            by_cut=metrics,
        )

"""Complete impression, same role and alternative role are separate signals."""

import json
import numpy as np
import torch

from ids_tree import OPS
from tree_ridge import SIDE, MAX, COUNT, ROLE, Vocabulary
from tree_data import Corpus
from tree_model import LIFT, ranges
from sources import hash_of


def channel(x):
    # layout ...,style,h,w,2 -> ...,4,h,w
    return x.movedim(-1, -3).flatten(-4, -3).contiguous()


class Tables:
    def __init__(self, root, device="cpu", training=False):
        self.device = device
        self.book = Corpus(root)
        self.reg = Vocabulary(self.book.rows["train"])
        path = root / "tree-effects"
        self.config = json.loads((path / "config.json").read_text())
        self.version = hash_of(path / "config.json")
        assert self.book.version == self.config["sources"]
        with np.load(path / "table.npz") as z:
            meta = dict(z)
        assert np.array_equal(meta["counts"], self.reg.count)

        def resident(v):
            t = torch.as_tensor(np.asarray(v), device=device)
            return t.long() if t.dtype in (torch.int32, torch.int64) else t

        def get(name):
            file = path / name
            if self.config["files"][name] != hash_of(file):
                raise ValueError("fitted tables changed")
            return np.load(file, mmap_mode="c")

        self.offset = resident(meta["offset"])
        self.arity = resident(meta["arity"])
        coef = get("effects.npy")
        whole = get("reduced.npy")
        if training:
            self.bounds = ranges(self.reg, coef, whole)
        self.coeff = channel(resident(coef))
        self.full = channel(resident(whole))
        self.terms = self.coeff + self.coeff[self.offset] / self.arity[:, None, None, None].to(
            self.coeff.dtype
        )
        del self.coeff
        self.structure = meta
        if training:
            self.residual = channel(resident(get("excluded.npy")))
            self.truth = resident(np.asarray(self.book.ink("train")).copy())
            self.t = {k: resident(v) for k, v in meta.items()}
            self.usable = resident(np.flatnonzero(meta["ok"]))
            self.lift = resident(np.flatnonzero(meta["lift"][:, 0, 1, COUNT] > 0))
            assert len(self.usable) and len(self.lift)
            # Slightly upweight rare operators without making individual
            # three-way examples as frequent as horizontal pairs.
            labels = meta["head"][meta["ok"]]
            counts = np.bincount(labels)
            f = (counts[labels].astype(float) + 38.0) ** -0.42
            self.weight = resident((f / f.sum()).astype("float32").cumsum())
            self.weight[-1] = 1.0

    def fetch(self, head, tokens, whole, extra=None, gains=None, residual=None):
        effects = self.terms[tokens[:, :, :, 0]].float()
        if gains is not None:
            effects = effects - gains[:, :, :, None, None, None] * residual[:, None, None].float()
        solo = self.full[whole.clamp_min(0)].float()
        solo.masked_fill_((whole < 0)[:, :, None, None, None], 0.0)
        valid = whole >= 0
        if extra is not None:
            available = whole == -2
            solo = torch.where(available[:, :, None, None, None], extra, solo)
            valid = valid | available
        counts = torch.cat([tokens[:, :, :, COUNT].float(), valid[:, :, None].float()], 2)
        source = tokens[:, :, 1, ROLE]
        features = torch.cat([effects, solo[:, :, None]], 2)
        return head, source, counts, features

    def materialize(self, group):
        heads, tokens, whole = zip(*group, strict=True)
        return tuple(
            torch.as_tensor(np.stack(v), dtype=torch.long, device=self.device)
            for v in (heads, tokens, whole)
        )

    def inversion(self, c):
        tags = self.reg.invert(c)
        if not tags[0, 1, COUNT]:
            return None
        return LIFT, tags, np.full(MAX, -1, np.int32)

    def composition(self, node):
        if isinstance(node, str) or not self.reg.layouts[node[0]]:
            return None
        tags, whole = self.reg.evidence(node)
        return OPS.index(node[0]) + 1, tags, whole

    def training_batch(self, batch, plain=False):
        d = self.device

        def rand(*shape):
            return torch.rand(*shape, device=d)

        inverse = rand(batch) < 0.128
        h = torch.searchsorted(self.weight, rand(batch)).clamp(max=len(self.weight) - 1)
        ids = torch.where(
            inverse, self.lift[torch.randint(len(self.lift), (batch,), device=d)], self.usable[h]
        )
        t = self.t
        head = torch.where(inverse, LIFT, t["head"][ids])
        tokens = torch.where(inverse[:, None, None, None], t["lift"][ids], t["tokens"][ids])
        whole = torch.where(inverse[:, None], -1, t["whole"][ids])
        gain = torch.where(inverse[:, None, None], t["restore"][ids], t["gain"][ids])
        _, src, n, x = self.fetch(head, tokens, whole, None, gain, self.residual[ids])
        if not plain:
            prob = rand(batch, MAX, 3)
            available = n > 0
            drop = torch.stack(
                [prob[:, :, 0] < 0.102, prob[:, :, 1] < 0.19, prob[:, :, 2] < 0.21], 2
            )
            keep = available & ~drop
            keep = torch.where(keep.any(2, keepdim=True), keep, available)
            # Use a changing subset of views for the independent form.
            on = rand(batch, MAX) > 0.18
            on[:, 0] = True
            keep = keep & ((~inverse[:, None]) | on)[:, :, None]
            src = src.masked_fill(~keep[:, :, 1], 0)
            n = n * keep
            x = x * keep[:, :, :, None, None, None]
            # An independently generated child may have a soft contour.
            # Make the parent robust to that case, without ever giving
            # it the ink of a held-out whole.
            a = x[:, :, 2]
            smooth = (a.roll(1, -2) + a.roll(-1, -2) + a.roll(1, -1) + a.roll(-1, -1)) * 0.25
            ratio = rand(batch, MAX, 1, 1, 1) ** 4 * 0.75
            x[:, :, 2] = a + ratio * (smooth - a)
        return (head, src, n, x), self.truth[ids]


def compress(logit):
    """The parent's auxiliary references use the same 64-pixel scale."""
    p = logit.float()
    pair = torch.stack([(3.15 * p).sigmoid(), p.clamp(-6.35, 6.35) * (20.0 / 96.0)], 2)
    return pair.reshape(len(p), 4, SIDE, 2, SIDE, 2).mean((3, 5))

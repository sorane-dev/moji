"""A frozen generator needs only per-font references and a masked opening."""

import json

import numpy as np
import torch

from tip_harvest import FAMILIES, observe
from tip_matrix import format_query, REF_MAX, DIMS, scaffold, BAND
from tip_set import context
from tip_net import restore
from sources import ROOT, hash_of


def pack(root):
    folder = root / "nibs"
    manifest = json.loads((folder / "matrix.json").read_text())
    if hash_of(folder / "basis.npz") != manifest["sha256"]:
        raise ValueError("curve basis changed")
    with np.load(folder / "basis.npz") as f:
        tags = f["tags"]
        ids = np.flatnonzero(tags[:, 2] == 4)
        origin = {name: f[name] for name in ["mean", "basis", "scale"]}
        fields = []
        for name in FAMILIES:
            a = folder / "data" / (name + ".npz")
            if hash_of(a) != manifest["sets"][name]["sha256"]:
                raise ValueError(f"curve observations changed for {name}")
            with np.load(a) as z:
                subset = np.flatnonzero(z["row"][:, 1] == 4)
                fields.append(format_query(z["feat"][subset], z["row"][subset, 2]))
        fields = np.concatenate(fields)
        raw = f["code"][ids] / f["scale"] ** 0.76
    q = np.zeros((len(FAMILIES), REF_MAX, 16), np.float32)
    y = np.zeros((len(FAMILIES), REF_MAX, DIMS), np.float32)
    mask = np.zeros((len(FAMILIES), REF_MAX), bool)
    for i in range(len(FAMILIES)):
        take = np.flatnonzero(tags[ids, 0] == i)
        m = len(take)
        q[i, :m], y[i, :m] = fields[take], raw[take]
        mask[i, :m] = True
    np.savez(folder / "press.npz", **origin, ref=q, path=y, mask=mask)


class Generator:
    def __init__(self, root, method="draw", device="cpu"):
        folder = root / "nibs"
        self.model, self.cfg = restore(folder / method, device)
        self.device = device
        with np.load(folder / "press.npz") as d:
            self.basis = d["basis"]
            self.mean = d["mean"]
            self.den = d["scale"] ** 0.76
            self.refs = tuple(
                torch.from_numpy(d[name]).to(device) for name in ("ref", "path", "mask")
            )

    @torch.inference_mode()
    def predict(self, site, source, seed=None, steps=8, temperature=1.0):
        images, features, kinds = map(np.stack, zip(*site))
        if isinstance(source, int):
            source = np.full(len(site), source)
        q = format_query(features, kinds)
        ink = context(images).astype(np.float32) / 128.0 - 0.32
        z = tuple(torch.as_tensor(v, device=self.device) for v in (q, ink, source))
        if seed is None:
            code = self.model.encode(z, self.refs)[1]
        else:
            noise = (
                np.random.default_rng(seed).standard_normal((len(site), DIMS)).astype(np.float32)
            )
            _, code = self.model.draw(
                z, self.refs, torch.from_numpy(noise).to(self.device), steps, temperature
            )
        residual = (code.cpu().numpy() * self.den) @ self.basis + self.mean
        return residual.reshape(len(site), -1, 2) * BAND + scaffold(features[:, 3], features[:, 2])

    def apply(self, rings, tips, source, seed=None, steps=8, owners=None):
        if not tips:
            return np.empty((0, 97, 2), np.float32)
        return self.predict(
            [(*observe(rings, t, owners), t.kind) for t in tips], source, seed, steps
        )


if __name__ == "__main__":
    pack(ROOT)

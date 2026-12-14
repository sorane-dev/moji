"""Precompute source-only plans for training episodes.

A request is a composition, never a target outline. Its two source fields
are predictions in the earlier Noto-derived role space. Use the version
of each placement summary and each fitted coefficient with the training
row left out. Freezing these shared models precedes learning transfer.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from cast_data import PROBES
from cool import pace
from fragment_fit import Arrange, summarize
from pieces_data import STYLES
from roles import load, context, as_ink, format_codes
from sources import ROOT, hash_of


def version(root):
    return {
        k: hash_of(root / k)
        for k in (
            "routed-arrange/model.safetensors",
            "routed-parts/config.json",
            "role-direct/model.safetensors",
            "role-data/lexicon.npz",
        )
    }


class Plan:
    def __init__(self, root, device="cpu"):
        self.root = root
        self.arr = Arrange(root, "routed")
        self.bank = self.arr.bank
        self.tables = [self.bank.row_data(i) for i in (0, 1)]
        self.response = load(root, device)
        self.version = version(root)
        self.rows = self.bank.rows
        self.letters = np.array([c for c, q, j in self.rows])
        self.by_symbol = {c: i for i, c in enumerate(self.letters)}
        self.retina = np.stack([m["box"] for m in self.tables]).mean(0)
        self.quality = np.stack([m["quality"] for m in self.tables]).mean(0)
        uncertain = 1.0 - np.stack([m["confidence"] for m in self.tables]).mean(0)
        seam = np.stack([m["method"] for m in self.tables])
        self.price = (
            13.0 * (1.0 - self.quality)
            + (uncertain * 1.65 + np.where(seam == 2, 2.2, np.where(seam == 3, 0.55, 0.0)).mean(0))[
                :, None
            ]
        )

    @torch.inference_mode()
    def positions(self, where):
        inputs = [summarize(self.bank, t)[1][where] for t in self.tables]
        answers = []
        for s, x in enumerate(inputs):
            flags = np.array([[self.rows[i][1][0] == "⿱", s] for i in where], np.float32)
            a, _ = self.arr.model(torch.from_numpy(x), torch.from_numpy(flags))
            b = a.numpy().clip(1.0, 127.0)
            b[:, :, 2:] = np.maximum(b[:, :, 2:], b[:, :, :2] + 3.0)
            answers.append(b)
        return np.mean(answers, 0)

    def request(self, formulas):
        estimates = []
        boxes = []
        for style in STYLES:
            estimates.append(self.response.generate(formulas, style)[0])
            boxes.append(self.arr.plan(formulas, style)[1])
        images = np.stack(estimates, 1)
        turns = np.array([q[0] == "⿱" for q in formulas])
        images[turns] = images[turns].transpose(0, 1, 3, 2)
        return images, np.mean(boxes, 0)

    def choices(self, formula, goal, glyphs, exclude="", take=1):
        """Request exactly one companion per side at inference.

        The restriction to available glyph IDs is applied before ranking.
        Candidate pixels of the target family do not enter this decision.
        """
        z = self.bank.members(formula)
        best = []
        avoid = glyphs.get(exclude, 0)
        for s, t in enumerate(z):
            candidates = self.bank.examples[int(t)]
            ids = np.asarray(
                [
                    i
                    for i in candidates
                    if self.rows[i][1] != formula
                    and glyphs.get(self.rows[i][0], 0) not in (0, avoid)
                ],
                dtype=np.int32,
            )
            if not len(ids):
                return None
            on = self.retina[ids, s] - goal[s]
            score = (
                np.abs(on).mean(1)
                + 0.48 * np.abs(on[:, 2:] - on[:, :2]).mean(1)
                + self.price[ids, s]
            )
            chosen = ids[np.argsort(score, kind="stable")[:take]]
            best.append(chosen[np.arange(take) % len(chosen)])
        if glyphs[self.rows[best[0][0]][0]] == glyphs[self.rows[best[1][0]][0]]:
            return None
        return np.stack(best)

    @torch.inference_mode()
    def precompute(self, device, batch):
        folder = self.root / "cast-guides"
        folder.mkdir(exist_ok=True, parents=True)
        count = self.bank.count[self.bank.codes] - 1
        use = (count.min(1) > 0) & ~np.isin(self.letters, list(PROBES))
        ids = np.flatnonzero(use)
        excluded = np.load(self.root / "role-data/excluded.npy", mmap_mode="r")
        assert len(excluded) == len(self.rows)
        start = monotonic()
        goals = self.positions(ids)
        target = folder / "ink.npy"
        out = np.lib.format.open_memmap(
            target.with_suffix(".tmp"), mode="w+", dtype=np.uint8, shape=(len(ids), 2, 128, 128)
        )
        net = self.response.net
        print("predicted placements", len(ids), round(monotonic() - start, 1), flush=True)
        for i in range(0, len(ids), batch):
            index = ids[i : i + batch]
            terms = torch.as_tensor(excluded[index], device=device)
            formulas = [self.rows[j][1] for j in index]
            flags = torch.as_tensor(context(count[index], formulas), device=device)
            turned = np.array([q[0] == "⿱" for q in formulas])
            for s in (0, 1):
                styles = torch.full((len(index),), s, device=device, dtype=torch.long)
                args = net.prepare(*format_codes(terms, flags, styles))
                image = torch.round(as_ink(net(*args)) * 255.0).to(torch.uint8).cpu().numpy()
                image[turned] = image[turned].transpose(0, 2, 1)
                out[i : i + len(index), s] = image
                pace(device)
            if i % (batch * 50) == 0:
                print(i, len(ids), round(monotonic() - start, 1), flush=True)
        out.flush()
        del out
        target.with_suffix(".tmp").replace(target)
        np.savez(
            folder / "placement.npz",
            ids=ids.astype("int32"),
            pos=goals,
            source=self.retina,
            price=self.price,
            counts=count[ids],
            paths=self.bank.codes,
        )
        cfg = dict(
            sources=self.version,
            n=len(ids),
            ink=hash_of(target),
            meta=hash_of(folder / "placement.npz"),
        )
        (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
        print("done", cfg["n"], round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--device", choices=["cuda", "cpu"], default="cpu")
    ap.add_argument("--batch", type=int, default=32)
    a = ap.parse_args()
    Plan(a.root, a.device).precompute(a.device, a.batch)

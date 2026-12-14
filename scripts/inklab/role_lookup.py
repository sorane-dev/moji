"""Inference from the conservative lexicon, with explicit optional fallbacks."""

from functools import lru_cache
import json

import numpy as np
import torch
from blocks import load_weights
from role_data import Lexicon, keys
from role_expand import role, symbol, spell
from role_transfer import term, Shift
from sources import hash_of


class Wider:
    def __init__(self, root):
        self.bank = Lexicon(root, "role-more")
        self.root = root
        self.whole = {
            c: q for c, q, _ in json.loads((root / "role-more/training.json").read_text())
        }
        self.refs = set(symbol(k) for k in self.bank.index if len(k) == 3)
        self.swap = None
        self.version = self.bank.version

    def ways(self, label):
        c = symbol(label)
        if label in self.bank.index:
            return "more"
        if c in self.refs:
            return "other"
        if c in self.whole:
            return "single"
        return "absent"

    def mode(self, q):
        ranking = ["more", "other", "single", "absent"]
        return max((self.ways(s) for s in keys(q)[1:]), key=ranking.index)

    def get_model(self):
        if self.swap is None:
            folder = self.root / "role-swap"
            cfg = json.loads((folder / "config.json").read_text())
            if cfg["lexicon"] != self.bank.version:
                raise ValueError("別の辞書で学習しました")
            self.swap = load_weights(Shift(), folder / "model.safetensors", "cpu")
            self.swap_hash = hash_of(folder / "model.safetensors")
        return self.swap

    @lru_cache(maxsize=512)
    @torch.inference_mode()
    def evidence(self, label, prior=False):
        c = symbol(label)
        target = role(label)
        choices = [j for j in range(4) if spell(c, j) in self.bank.index]
        if not choices:
            if c in self.whole:
                choices = [4]
            else:
                raise ValueError(f"「{c}」は他の位置での用例も見つかりません")
        descriptions = []
        a = []
        freq = []
        for j in choices:
            v, n = term(self.bank, c, j, self.whole)
            a.append(v.transpose(0, 3, 1, 2).reshape(4, 64, 64))
            freq.append(n)
            descriptions.append(dict(id=self.whole[c] if j == 4 else spell(c, j), examples=n))
        images = torch.tensor(np.stack(a))
        src = torch.tensor(choices)
        dest = torch.full_like(src, target)
        maps = self.get_model()(
            images, src, dest, torch.tensor(freq, dtype=torch.float32), only_prior=prior
        )
        # Use the most frequent alternative role. Averaging several transformed
        # hypotheses could hide a disagreement in the number of internal strokes.
        k = int(np.argmax(freq))
        estimate = maps[k].numpy().reshape(2, 2, 64, 64).transpose(0, 2, 3, 1)
        return estimate, dict(source=descriptions[k], candidates=descriptions)

    def form(self, q, prior=False):
        a = []
        sizes = []
        notes = []
        for label in keys(q)[1:]:
            if label in self.bank.index:
                val, n = term(self.bank, symbol(label), role(label), self.whole)
                note = dict(source=dict(id=label, examples=n))
            else:
                val, note = self.evidence(label, prior)
                # Tell the decoder how sparse the substitute is. Report real
                # counts separately: predicted roles have zero observations.
                n = 2
            a.append(val)
            sizes.append(n)
            notes.append(dict(role=label, regime=self.ways(label), **note))
        return np.stack(a), sizes, notes


@lru_cache(maxsize=2)
def expansion(root):
    return Wider(root)


def codes(base, root, formulas, method="strict"):
    wider = None if method == "strict" else expansion(root)

    def one(q):
        counts = base.support(q)
        if min(counts) > 0 and method != "more":
            s, n = base.role([q])
            return (
                s[0],
                n[0],
                [
                    dict(role=k, regime="strict", source=dict(id=k, examples=i))
                    for k, i in zip(keys(q)[1:], counts)
                ],
            )
        if wider is None:
            base.ids(q)
            raise ValueError("式を確認してください")
        if method == "more":
            wider.bank.ids(q)
        return wider.form(q, method == "affine")

    z, n, notes = zip(*(one(q) for q in formulas), strict=True)
    return np.stack(z), np.stack(n), list(notes)

"""Render one field of ink given readings, optional forms and join requests."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import torch

from column_bank import PITCH
from column_clarity import RELEASE
from column_ink import net_from
from column_plan import platform
from jibo_data import read
from kuzu import sample
from linked_data import candidates
from linked_model import restore
from sources import hash_of


@dataclass(frozen=True)
class Method:
    planner: str = "forms"
    paint: str = "spelled"
    clarity: float = 2.18
    pull: float = 0.54
    window: str = "brush"
    force: float = 1.0
    chart: bool = True
    temp: float = 1.0


CHOICES = {
    # Original column policy, irrespective of requested form.
    "calm": Method("prior", "prior"),
    # Old chart bank, tilt candidate slots by training p(form|slot).
    "prefer": Method("prefer", "prior"),
    # New planning bank, frozen original column model.
    "charts": Method("forms", "prior"),
    # Learning the labelled field without feeding a chart.
    "tokens": Method(chart=False, pull=0.0),
    # New flow conditioned on charts without a consistency step.
    "flow": Method(pull=0.0),
    "clear": Method(),
    "unweighted": Method(clarity=0.0),
    "gentle": Method(pull=0.31),
    "extra": Method(pull=0.74),
    "lucid": Method(window=""),
    "pressure": Method(force=1.6),
    "sharp": Method(force=1.45, pull=0.68),
    "quiet": Method(temp=0.72),
    "quiet_extra": Method(temp=0.72, pull=0.74, force=1.4),
}


class Linked:
    def __init__(self, root, device="cpu", model=None):
        bank = root / "linked-bank/bank.npz"
        self.root, self.device = root, device
        self.cfg = read(bank.with_name("config.json"))
        self.pad = self.cfg["pad"]
        self.lookup, self.names = candidates(self.cfg)
        self.classes = self.cfg["classes"]
        self.mapping = {chr(v): i for i, v in enumerate(self.classes, 1)}
        self.items = {c: k for k, c in enumerate(self.names) if c}
        self.hashes = {"bank": hash_of(bank)}
        assert self.hashes["bank"] == self.cfg["bank"]
        with np.load(bank) as z:
            self.avg = z["avg"]
            self.count = z["count"]
            self.parent = z["parent"]
            self.sound = z["sound"]
            self.bias = torch.tensor(z["bias"], device=device)
            # Label amounts in the old slots. Prefer slots that are rare
            # under other variants. Smooth empty slots and rare letters.
            coarse = z["coarse"].astype(np.float64)
            den = np.zeros_like(self.count[: self.pad + 1], dtype=np.float64)
            np.add.at(den, self.sound, coarse)
            fraction = (coarse.sum(1) + 0.25) / (den[self.sound].sum(1) + 0.5)
            likelihood = (coarse + 0.08 * fraction[:, None]) / (den[self.sound] + 0.08)
            bonus = 1.8 * np.log(likelihood.clip(1.0e-6))
            bonus[0] = 0.0
            self.bonus = bonus.astype("float32")
        self.present = np.r_[False, self.count[self.pad + 1 :].sum(1) > 0]
        self.tables = {}
        self.models = {}
        self.model = model or root / "linked-ink"
        base = read(root / "column-bank/config.json")
        self.books = base["books"]
        self.training = read(root / "column-ink/config.json")["train_books"]
        assert self.classes == base["classes"] and self.cfg["base"] == base["bank"]

    def planner(self, which):
        explicit = which == "forms"
        if explicit not in self.tables:
            key = "linked-plan" if explicit else "column-plan"
            src = read(self.root / key / "config.json")
            assert src["source"] == self.cfg["bank" if explicit else "base"]
            self.tables[explicit] = platform(self.root, self.device, linked=explicit)
            self.hashes[key] = hash_of(self.root / key / "model.safetensors")
        return self.tables[explicit]

    def network(self, which):
        if which not in self.models:
            if which == "prior":
                net, cfg = net_from(self.root, self.device)
                assert cfg["bank"] == self.cfg["base"]
                path = self.root / "column-ink"
            elif which == "spelled":
                net, cfg = restore(self.root, self.device, self.model)
                assert cfg["bank"] == self.cfg["bank"] and cfg["forms"] == self.names[1:]
                path = self.model
            else:
                raise ValueError(which)
            assert cfg["books"] == self.books and cfg["classes"] == self.classes
            self.hashes[which] = hash_of(path / "model.safetensors")
            self.models[which] = net
        return self.models[which]

    def check(self, y, v):
        if y.ndim != 2 or y.shape != v.shape or not 2 <= y.shape[1] <= 12:
            raise ValueError("一列あたり2〜12字です")
        if (y <= 0).any() or (y > self.pad).any() or (v < 0).any() or (v >= len(self.names)).any():
            raise ValueError("文字または字母の番号を確認してください")
        keep = v > 0
        if not self.lookup[y[keep], v[keep]].all():
            raise ValueError("指定した字形と読みが一致しません")
        return np.where(self.present[v], v, 0)

    def extended(self, y, v):
        return np.where(self.present[v], self.pad + v, y)

    @torch.inference_mode()
    def layout(self, spec, y, v, seeds, b=None, links=None, temp=1.0, fixed=None):
        v = self.check(y, v)
        b = b if b is not None else np.zeros(len(y), np.int64)
        composer = self.planner(spec.planner)
        keys = self.extended(y, v) if spec.planner == "forms" else y
        # The first part of the bank is the unmodified reading-only plan.
        pref = self.bias * spec.clarity if spec.clarity else None
        custom = (
            torch.tensor(self.bonus[v], device=self.device) if spec.planner == "prefer" else None
        )
        tags = composer.choose(
            keys,
            b,
            seeds,
            links,
            temp=max(0.1, temp * spec.temp),
            fixed=fixed,
            preference=pref,
            per_location=custom,
        )
        if (self.count[keys, tags[:, :, 1]] <= 0).any():
            raise ValueError("この字形は連続生成に対応していません")
        return tags

    @torch.inference_mode()
    def redraw(self, spec, y, v, seeds, b, tags, steps, guide, amount=0.0, height=0.0, pull=None):
        net = self.network(spec.paint)
        v = self.check(y, v)
        keys = self.extended(y, v)
        marks = keys if spec.planner == "forms" else y
        ids = keys if spec.paint == "spelled" else y
        a = np.asarray(tags)
        if a.shape != (*y.shape, 4) or np.any(a[:, -1, 0] != -1):
            raise ValueError("連続字の設定を確認してください")
        if (self.count[marks, a[:, :, 1]] == 0).any():
            raise ValueError("この字の指定された配置がありません")
        chart = self.avg[marks, a[:, :, 1]].reshape(len(y), 16 * y.shape[1], 16)
        if not spec.chart:
            chart = np.zeros_like(chart)
        inp = torch.as_tensor(ids, device=self.device, dtype=torch.long)
        token = net.token(
            inp, torch.as_tensor(a, device=self.device, dtype=torch.long), amount, height
        )
        if spec.force != 1.0:
            base = net.code.base(net.code.parent[inp])
            token = token + (spec.force - 1.0) * (net.code(inp) - base)
        rate = spec.pull if pull is None else pull
        if rate:
            rate = ("fade", rate, RELEASE.get(spec.window))
        ink = sample(
            net, ids, b, seeds, steps, guide, charts=chart, embedding=token, consistency=rate
        )
        return (
            np.rint(ink * 255.0).astype("uint8"),
            np.exp(PITCH[a[:, :, 2]] + height * 0.108 / 0.28),
            chart,
        )

    def generate(
        self,
        spec,
        y,
        v,
        seeds,
        b=None,
        steps=20,
        guide=1.55,
        links=None,
        temp=1.0,
        fixed=None,
        keep=None,
        amount=0.0,
        height=0.0,
        pull=None,
    ):
        if b is None:
            b = np.zeros(len(y), np.int64)
        tags = self.layout(spec, y, v, seeds, b, links, temp, fixed)
        if keep is not None:
            # A matched intervention only replaces the selected coarse
            # form. Preserve advances, density, joins and all other layouts.
            old, change = keep
            chosen = tags[:, :, 1].copy()
            if old.shape != tags.shape or change.shape != y.shape:
                raise ValueError("対照の形を確認してください")
            tags = old.copy()
            tags[:, :, 1] = np.where(change, chosen, old[:, :, 1])
        ink, pitch, chart = self.redraw(
            spec, y, v, seeds, b, tags, steps, guide, amount, height, pull
        )
        return dict(ink=ink, tags=tags, pitch=pitch, chart=chart)


@lru_cache(maxsize=2)
def system(root, device="cpu"):
    return Linked(root, device)

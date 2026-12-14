"""One continuous ink field for a whole vertical line of Japanese text."""

from functools import lru_cache
import json
import math

import cv2
import numpy as np
import torch
from torch import nn

from archive import ROOT
from blocks import load_weights
from column_bank import PITCH, AMOUNT
from kuzu import BIAS, SIGMA, Scribe, sample
from sources import hash_of


class Line(Scribe):
    def __init__(self, size, books, d=64):
        super().__init__(size, books, d=d, planned=True, joining=True)
        c = d * 4
        self.neighbor = nn.Embedding(3, c, padding_idx=0)
        nn.init.zeros_(self.neighbor.weight)
        self.pitch = nn.Sequential(
            nn.Linear(4, c // 2, bias=False), nn.SiLU(), nn.Linear(c // 2, c, bias=False)
        )

    def token(self, y, tags, amount=0.0, height=0.0):
        # A -1 value denotes an unobserved decision. Separate contributions
        # for connections at entry and exit preserve the direction of writing.
        right = tags[:, :, 0] + 1
        left = torch.cat([torch.zeros_like(right[:, :1]), right[:, :-1]], 1)
        scale = torch.clamp((left > 0).float() + (right > 0).float(), min=1).rsqrt()
        gesture = (
            (self.link(left) + self.link(right)) * scale[:, :, None]
            + self.neighbor(left)
            - self.neighbor(right)
        )
        tags = tags.float()
        pitch = tags[:, :, 2]
        ink = tags[:, :, 3]
        v = torch.stack(
            [
                ((pitch - 8) * 0.28 + height) * (pitch >= 0),
                ((ink - 5) * 0.39 + amount) * (ink >= 0),
                (pitch >= 0).float(),
                (ink >= 0).float(),
            ],
            2,
        )
        return self.code(y) + gesture + 0.49 * self.pitch(v)


def velocity(net, x, y, b, tags, charts, drop=True, generator=None):
    n = len(x)
    device = x.device
    if drop:
        draw = torch.rand((7, n), generator=generator, device=device)
        keep = draw[0] > 0.115
        y = y * (keep & (draw[1] > 0.08))[:, None]
        b = b * keep * (draw[2] > 0.35)
        tags = tags.clone()
        for j, k in enumerate((0, 2, 3)):
            v = tags[:, :, k]
            tags[:, :, k] = torch.where((keep & (draw[3 + j] > 0.115))[:, None], v, -1)
        chart = charts * (keep & (draw[6] > 0.125))[:, None, None]
        charts = chart * (0.93 + 0.14 * torch.rand((n, 1, 1), generator=generator, device=device))
    emb = net.token(y, tags)
    t = (torch.arange(n, device=device) + torch.rand((n,), device=device, generator=generator)) / n
    angle = (t * math.pi * 0.5)[:, None, None]
    c, s = angle.cos(), angle.sin()
    z = torch.randn(x.shape, device=device, generator=generator)
    clean = (x.float() / 255.0 - BIAS) / SIGMA
    v = net(c * z + s * clean, t, y, b, charts, emb)
    return (v - (c * clean - s * z)).square().mean()


def net_from(root, device):
    folder = root / "column-ink"
    cfg = json.loads((folder / "config.json").read_text())
    model = Line(len(cfg["classes"]), len(cfg["books"]), cfg["d"])
    return load_weights(model, folder / "model.safetensors", device), cfg


def arcs(ink, pitch, scale=1.0, pad=3.0):
    """Undo the vertical change of coordinates without making seams.

    'pitch' is the advance in units of a 64-pixel em. Every boundary has one
    shared ordinate. Resample the whole strip with the inverse monotone map.
    """
    n = len(pitch)
    if ink.shape != (64 * n, 64) or not np.isfinite(pitch).all() or np.min(pitch) <= 0:
        raise ValueError("incorrect strip geometry")
    if not 0.1 <= scale <= 8 or max(pitch) > 4 or pad < 0:
        raise ValueError("incorrect scaling")
    up = 64 * scale
    ys = np.r_[pad * scale, pad * scale + up * np.cumsum(pitch, dtype="float64")]
    h, w = int(math.ceil(ys[-1] + pad * scale)), round(up)
    v = np.interp(np.arange(h) + 0.5, ys, 64 * np.arange(n + 1)) - 0.5
    v[(np.arange(h) + 0.5 < ys[0]) | (np.arange(h) + 0.5 >= ys[-1])] = -4.0
    u = (np.arange(w) + 0.5) * (64.0 / w) - 0.5
    maps = np.meshgrid(u.astype("float32"), v.astype("float32"))
    out = cv2.remap(
        ink, *maps, interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0
    )
    return out, ys


class Scroll:
    def __init__(self, root=ROOT, device="cpu"):
        from column_plan import platform

        self.composer = platform(root, device)
        self.root = root
        self.net, self.cfg = net_from(root, device)
        self.device = device
        self.classes = self.cfg["classes"]
        self.books = self.cfg["books"]
        self.train_books = self.cfg["train_books"]
        with np.load(root / "column-bank/bank.npz") as z:
            self.avg = z["avg"]
        desc = json.loads((root / "column-plan/config.json").read_text())
        assert (
            self.cfg["bank"]
            == desc["source"]
            == json.loads((root / "column-bank/config.json").read_text())["bank"]
        )
        self.checks = {
            q: hash_of(root / q / "model.safetensors") for q in ("column-plan", "column-ink")
        }

    def blend(self, y, tags, emb, method):
        from column_mix import Affinity

        if not hasattr(self, "affinity"):
            self.affinity = Affinity(self.root, self)
        return self.affinity.pair(self.net, y, tags, emb, method)

    def stitch(self, y, tags, chart, seeds, method, rate):
        if method == "faint":
            return chart, ("fade", rate)
        from stitch_net import Stitch

        if not hasattr(self, "seam"):
            self.seam = Stitch(self.root)
        return self.seam.guide(y, tags, chart, seeds, method), rate

    def prefer(self, method):
        from column_clarity import CHOICES, table

        if method not in CHOICES:
            return None, 1.0, False
        if not hasattr(self, "evidence"):
            self.evidence, self.version = table(self.root, self.device)
        bias, temp, fade = CHOICES[method]
        return self.evidence * bias, temp, fade

    def letters(self, text, book=""):
        if not 2 <= len(text) <= 12:
            raise ValueError("二字から十二字の列を指定してください")
        unknown = "".join(c for c in text if ord(c) not in self.classes)
        if unknown:
            raise ValueError("連続生成の対象外です　" + unknown)
        if book and book not in self.train_books:
            raise ValueError("学習した書誌を選んでください")
        return [self.classes.index(ord(c)) + 1 for c in text], self.books.index(
            book
        ) + 1 if book else 0

    @torch.inference_mode()
    def hints(self, y, tags, amount=0.0, height=0.0):
        n, k = y.shape
        idx = tags[:, :, 1]
        chart = self.avg[y, idx.clip(0)] * (idx >= 0)[:, :, None, None].astype("float32")
        token = self.net.token(
            torch.as_tensor(y, dtype=torch.long, device=self.device),
            torch.as_tensor(tags, dtype=torch.long, device=self.device),
            amount,
            height,
        )
        return chart.reshape(n, 16 * k, 16), token.cpu().numpy()

    def generate(
        self,
        text,
        book="",
        seed=1234,
        count=3,
        steps=22,
        guide=1.5,
        links=None,
        base=False,
        temp=1.0,
        amount=0.0,
        height=0.0,
        consistency=0.0,
        manual=None,
        method="planned",
    ):
        if (
            not 1 <= count <= 12
            or not 0 <= seed <= 10**12
            or not 6 <= steps <= 48
            or not 0 <= guide <= 3.5
        ):
            raise ValueError("生成条件が範囲外です")
        if not -1.25 <= amount <= 1.25 or not -1 <= height <= 1 or not 0 <= consistency <= 1.25:
            raise ValueError("墨の量、送り、誘導は範囲内で指定してください")
        ids, book_id = self.letters(text, book)
        y = np.tile(ids, (count, 1))
        b = np.full(count, book_id)
        if links is not None:
            if len(links) != len(text) - 1 or any(q not in (-1, 0, 1) for q in links):
                raise ValueError("接続は字間ごとに指定します")
            links = np.tile(links, (count, 1))
        seeds = list(range(seed, seed + count))
        if manual is not None:
            if not isinstance(manual, list) or len(manual) != len(text):
                raise ValueError("一字ごとに設定を指定してください")
            for j, row in enumerate(manual):
                if not isinstance(row, list) or len(row) != 4:
                    raise ValueError("字ごとに4項目が必要です")
                for k, v in enumerate(row):
                    if v is None:
                        continue
                    if type(v) is not int or not 0 <= v < (2, 48, len(PITCH), len(AMOUNT))[k]:
                        raise ValueError("文字の設定が範囲外です")
                    if k == 1 and self.composer.priors[ids[j], 2 + v] < -100:
                        raise ValueError("この字形の例がありません")
                    if k == 0 and j == len(text) - 1:
                        raise ValueError("末尾の接続は空欄にしてください")
        preference, factor, fade = self.prefer(method)
        tags = self.composer.choose(
            y, b, seeds, links, base, max(0.1, temp * factor), fixed=manual, preference=preference
        )
        chart, emb = self.hints(y, tags, amount, height)
        net = self.net
        from stitch_net import METHODS

        if preference is not None:
            if fade:
                from column_clarity import WINDOW

                consistency = ("fade", consistency, WINDOW.get(method))
        elif method in METHODS:
            chart, consistency = self.stitch(y, tags, chart, seeds, method, consistency)
        elif method != "planned":
            net, emb = self.blend(y, tags, emb, method)
        ink = sample(
            net, y, b, seeds, steps, guide, charts=chart, embedding=emb, consistency=consistency
        )
        pitch = np.exp(PITCH[tags[:, :, 2]] + height * 0.108 / 0.28)
        return np.rint(ink * 255).astype("uint8"), pitch, tags, chart


@lru_cache(maxsize=2)
def load_scroll(root, device="cpu"):
    return Scroll(root, device)

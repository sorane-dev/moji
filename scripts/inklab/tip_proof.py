"""Typeset proof cuts with the quantized browser weights.

Column order stays fixed. Only the newly drawn arcs are coloured.
All dimensions use a common scale within each column group.
"""

from argparse import ArgumentParser
from base64 import b64decode
from pathlib import Path
import zlib

from PIL import Image, ImageDraw, ImageFont
import numpy as np

from sources import ROOT
from tip_arcs import bez
from tip_engine import load, candidates
from tip_ffi import Runtime, cubics
from tip_harvest import observe
from tip_set import context
from tip_matrix import format_query, scaffold, BAND
from tip_reference import table
from tip_web import forms
from cap_graft import preserved

INK = "#172a28"
SUB = "#56635e"
RED = "#ad402d"
BG = "#faf9f4"
LINE = "#d9d9cd"
MUTE = "#41776d"
S = 3


def unpack(value):
    return np.frombuffer(zlib.decompress(b64decode(value)), dtype="<f4")


def sampled(ctrl):
    return (bez(np.arange(33) / 32.0) @ ctrl).reshape(-1, 2)


def exact(r, t0, t1):
    n = len(r.lines)
    x = preserved(r.controls[:, :3], t0, t1 + (n if t1 <= t0 else 0))
    return sampled(np.concatenate([x, np.vstack([x[1:, 0], r.at(t1)])[:, None]], axis=1))


class Page:
    def __init__(self, root):
        self.root = root
        self.raw = load(root)
        self.runtime = Runtime(root)
        self.mean, self.basis, self.scale = table(root)
        self.hands = forms(root)
        self.fonts = {}
        self.on = -1

    def font(self, name, size):
        if (name, size) not in self.fonts:
            path = self.root / "sources/fonts" / ("Noto" + name + ".ttc")
            self.fonts[name, size] = ImageFont.truetype(str(path), int(size * S), index=0)
        return self.fonts[name, size]

    def text(self, x, y, words, sz, color=INK, variant="SansCJK-Regular", anchor="lm"):
        self.draw.text(
            (x * S, y * S), words, font=self.font(variant, sz), fill=color, anchor=anchor
        )

    def start(self, w, h):
        self.w, self.h = w, h
        self.image = Image.new("RGB", (S * w, S * h), BG)
        self.draw = ImageDraw.Draw(self.image)

    def rule(self, x, y, w, color=LINE, bold=1):
        self.draw.line([x * S, y * S, (x + w) * S, y * S], fill=color, width=bold * S)

    def save(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.image.resize((self.w, self.h), Image.Resampling.LANCZOS).save(path)

    def condition(self, i):
        h = self.hands[i]
        if self.on != i:
            z = unpack(h["rows"]).reshape(-1, 56)
            self.runtime.set_examples(z[:, :16], z[:, 16:])
            self.sig = unpack(h["joins"]).reshape(4, 97, 4)
            self.on = i
        return h

    def propose(self, i, rings, tips, owners):
        if not tips:
            return []
        self.condition(i)
        photos, f = map(np.stack, zip(*(observe(rings, t, owners) for t in tips)))
        k = np.asarray([t.kind for t in tips])
        f = np.round(f.astype(float), 5).astype(np.float32)
        query = format_query(f, k)
        z = self.runtime.draw(query, context(photos).astype(np.float32) / 128.0 - 0.32)
        y = ((z * self.scale) @ self.basis + self.mean).reshape(-1, 97, 2) * BAND + scaffold(
            f[:, 3], f[:, 2]
        )
        return self.runtime.finish(y, f, k, self.sig)

    def shapes(self, c, i, gothic=False):
        sans = self.hands[i]["sans"] if i >= 0 else gothic
        rings, tips, owners = candidates(self.raw[c], sans)
        selection = {t.layer: t for t in tips}
        result = self.propose(i, rings, tips, owners) if i >= 0 else [None] * len(tips)
        redrawn = {t.layer: piece for t, piece in zip(tips, result)}
        body = []
        terminals = {}
        for j, r in enumerate(rings):
            t = selection.get(j)
            if t is None:
                body.append(sampled(r.controls))
                continue
            alt = redrawn[j]
            main = exact(r, t.after, t.before)
            if alt is None or not alt[0]:
                end = exact(r, t.before, t.after)
                turns = np.empty((0, 2))
            else:
                cub, _ = cubics(alt[3])
                end = t.world(sampled(cub))
                turns = t.world(alt[2][:, 1:])
            body.append(main)
            terminals[owners[j]] = (t.kind, end, turns)
        return body, terminals

    def polygon(self, p, color):
        self.draw.polygon(list(map(tuple, p * S)), fill=color)

    def glyph(self, c, i, x, y, size=180, gothic=False, tint=True):
        body, arcs = self.shapes(c, i, gothic)
        for p in body:
            self.polygon(p * (size / 1000.0) + [x, y], INK)
        for k, p, marks in arcs.values():
            self.polygon(p * (size / 1000.0) + [x, y], RED if tint and i >= 0 else INK)
        return arcs

    def cap(self, arcs, k, x, y, scale, points=True):
        _, p, v = next(z for z in arcs.values() if z[0] == k)
        shift = np.asarray([x, y]) - (np.max(p, 0) + np.min(p, 0)) * scale * 0.5
        self.polygon(p * scale + shift, INK)
        if points:
            for a, b in v * scale + shift:
                a *= S
                b *= S
                r = 3.7 * S
                self.draw.ellipse([a - r, b - r, a + r, b + r], fill=RED, outline=BG, width=S)


def specimen(root, out):
    page = Page(root)
    page.start(1590, 1392)
    text = page.text
    page.rule(60, 45, 1470, INK, 2)
    text(60, 82, "moji    /    筆端の実験室", 21, RED, "SansCJK-Bold")
    text(1528, 82, "同じ骨格で比べる   01   明朝", 20, SUB, anchor="rm")
    text(57, 155, "鱗を立てる。払いを絞る。はねを返す。", 54, INK, "SerifCJK-Bold")
    text(61, 229, "「木」と「小」の画の途中で切り、先端だけを手本16字から描き直しました。", 25)
    text(61, 292, "手本にした書体", 20, SUB)
    text(485, 292, "印字  ／  赤い部分を生成", 20, RED, anchor="mm")
    caps = [802, 1002, 1203, 1425]
    for x, w in zip(caps, ["鱗", "左払い", "右払い", "はね"]):
        text(x, 292, w, 21, SUB, anchor="mm")
    for j, i in enumerate([-1, 0, 1, 2, 3]):
        top = 329 + 191 * j
        page.rule(60, top, 1470, INK if not j else LINE, 2 if not j else 1)
        label = "KAGE 明朝 v6" if i < 0 else page.hands[i]["name"]
        text(62, top + 77, label, 25, INK, "SansCJK-Bold")
        text(
            62,
            top + 118,
            ["元の輪郭", "山の頂点に角", "曲線から斜面へ", "角を立てずに結ぶ", "丸くふくらむ先端"][
                j
            ],
            19,
            SUB,
        )
        a = page.glyph("木", i, 300, top + 5, 179)
        b = page.glyph("小", i, 482, top + 5, 179)
        for k, x in enumerate(caps):
            page.cap(b if k == 3 else a, k, x, top + 96, 0.79)
    page.rule(60, 1285, 1470, INK, 2)
    text(62, 1324, "赤い点はモデルが選んだ角。拡大図は先端の切り口で閉じています。", 20, SUB)
    text(
        62,
        1361,
        "手本の書体そのものではありません。形が見やすい例で、読みやすさや好みは未評価です。",
        19,
        SUB,
    )
    text(1528, 1344, "GlyphWiki   /   moji   /   Ink Lab", 19, SUB, anchor="rm")
    page.save(out)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/nibs.png"))
    a = p.parse_args()
    specimen(a.root, a.out)

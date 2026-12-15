"""Typeset the inspection plate from the actual paths. No example is retouched."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from elastic_curves import Contours, polygon, render
from kana_data import PANEL, QUERY, names, positions
from metrics import compare
from panel_context import read_json
from ribbon_exam import STEPS, Exam, legal, safety
from ribbon_eye import FOLDER
from ribbon_types import drawings, raster
from sources import ROOT, fonts

INK = "#162425"
ACCENT = "#087363"
MUTED = "#52625f"
RED = "#ad522d"
PAPER = "#f8f7f2"
LINE = "#ccd1c7"
WHITE = "#ffffff"
TINT = "#e3efe9"
GRID = "#d8e5dd"


class Board:
    def __init__(self, root, w, h):
        self.root = root
        self.w = w
        self.h = h
        self.img = Image.new("RGB", (w, h), PAPER)
        self.d = ImageDraw.Draw(self.img)
        self.files = fonts(root)
        self.exam = Exam(root)
        self.saved = read_json(root / FOLDER / "exam.json")
        self.cache = {}

    def text(self, x, y, text, size, color=INK, face="regular", align="lm"):
        key, size0 = {
            "regular": ("NotoSansCJK-Regular", size),
            "bold": ("NotoSansCJK-Bold", size),
            "title": ("NotoSerifCJK-Bold", size),
        }[face]
        font = ImageFont.truetype(self.files[key], size0)
        self.d.text((x, y), str(text), font=font, fill=color, anchor=align)

    def fill(self, x, y, w, h, color):
        self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=color)

    def rule(self, x, y, w, color=LINE):
        self.fill(x, y, w, 2, color)

    def glyph(self, mat, x, y, n, color=INK):
        stamp = Image.fromarray(mat).resize((n, n), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (n, n), color)
        self.img.paste(tile, (x - n // 2, y - n // 2), stamp)

    def face(self, i):
        if i not in self.cache:
            self.cache[i] = (
                Contours(self.files[names()[i]]),
                self.exam.requests(i, QUERY),
                drawings(self.root, i),
            )
        return self.cache[i]

    def original(self, i, c):
        return render(*polygon(self.face(i)[0].get(c))[:3], 512)

    def set(self, i, c):
        face, requests, library = self.face(i)
        row, x = library[c]
        req, tip = requests[c]
        a = self.exam.pen(row, x, req, STEPS["all"])
        y, _ = safety(self.exam.guard, row, x, a)
        z = self.exam.pen.release(row, y, tip)
        if z is None or not legal(self.exam.guard, row, z):
            z = y
        score = self.saved["scores"][names()[i]]
        for key, t in zip(["press", "assured", "all"], [x, y, z], strict=True):
            expected = score[key]["iou"][QUERY.index(c)]
            goal = self.exam.truth[i, self.position(c)]
            measured = compare(raster(row, t)[None], goal[None])["iou"][0]
            assert abs(measured - expected) < 1e-8
        return [raster(row, g, 512) for g in [x, y, z]] + [self.original(i, c)]

    @staticmethod
    def position(c):
        from kana_data import SEQUENCE

        return SEQUENCE.index(c)

    def finish(self, path):
        for face, _, _ in self.cache.values():
            face.close()
        self.img.save(path, optimize=True)
        print(path, path.stat().st_size, flush=True)


def main(root, path):
    b = Board(root, 1760, 1400)
    b.fill(0, 0, 1760, 10, ACCENT)
    b.text(72, 65, "作字室　／　かなの試し刷り", 26, ACCENT, "bold")
    b.text(1688, 65, "MOJI    •    INK LAB      01", 23, MUTED, "bold", "rm")
    b.text(70, 144, "「き」のどこを「さ」に生かせるか", 61, INK, "title")
    b.text(
        73,
        215,
        "「さ」を含まない手本32字から横画の反り、線幅、折り返しを別々に推定。右端の実物と見比べる。",
        28,
        MUTED,
    )
    b.fill(70, 270, 1620, 981, WHITE)
    centers = [401, 678, 953, 1227, 1531]
    b.fill(1091, 270, 273, 981, TINT)
    b.fill(1364, 270, 2, 981, LINE)
    b.rule(70, 270, 1620, INK)
    b.text(94, 321, "BIZ UD", 25, MUTED, "bold")
    for j, (x, label) in enumerate(
        zip(centers, ["手本の一つ", "初稿", "画を補正", "終筆も判定", "比較用の実字"], strict=True)
    ):
        b.text(x, 320, label, 27, ACCENT if j == 3 else INK, "bold", "mm")
    b.rule(70, 369, 1620)
    for j, i in enumerate(positions("test")[:4]):
        center = 480 + j * 220
        if j:
            b.rule(70, center - 110, 1620)
        b.text(94, center - 29, "ゴシック" if j < 2 else "明朝", 30, INK, "bold")
        b.text(94, center + 24, "太字" if j % 2 == 0 else "標準", 25, MUTED)
        mats = [b.original(i, "き"), *b.set(i, "さ")]
        for u, (x, mat) in enumerate(zip(centers, mats, strict=True)):
            b.glyph(mat, x, center, 191, ACCENT if u in [0, 3] else INK)
    b.rule(70, 1251, 1620, INK)
    b.text(
        72,
        1303,
        "ゴシックでは折り返しを外し、明朝では残した。明朝の太字には、実物よりも太く平たい終筆が残る。",
        26,
    )
    b.text(
        72,
        1361,
        "手本・比較　© 2022 The BIZ UDGothic Project Authors / The BIZ UDMincho Project Authors      ｜      字形を見ながら検討した4例",
        22,
        MUTED,
    )
    b.finish(path)


def cases(root, path):
    b = Board(root, 1740, 1350)
    b.fill(0, 0, 1740, 10, ACCENT)
    b.text(64, 63, "作字室　／　かなの試し刷り", 26, ACCENT, "bold")
    b.text(1676, 63, "MOJI    •    INK LAB      02", 23, MUTED, "bold", "rm")
    b.text(63, 135, "効果の大きい字と、崩れやすい字", 55, INK, "title")
    b.text(
        64,
        202,
        "試験13書体で、初稿に対する輪郭の重なりの変化を文字別に集計。見本は全列で同じ書体を表示。",
        26,
        MUTED,
    )
    scores = b.saved["scores"]
    arr = np.mean([[scores[n][k]["iou"] for k in ("press", "all")] for n in PANEL["test"]], 0)
    delta = arr[1] - arr[0]
    ids = delta.argsort()
    for col, items in enumerate([ids[-4:][::-1], ids[:4]]):
        x = 64 + col * 828
        h = ACCENT if col == 0 else RED
        b.fill(x, 254, 784, 896, WHITE)
        b.fill(x, 254, 784, 75, h)
        b.text(x + 28, 289, "改善の大きい4字" if not col else "低下の大きい4字", 29, WHITE, "bold")
        for i, c in enumerate(["初稿", "補正後", "実字", "平均差"]):
            b.text(x + 96 + i * 196, 376, c, 26, MUTED, "bold", "mm")
        for i, j in enumerate(items):
            y = 508 + i * 183
            c = QUERY[j]
            b.rule(x, y - 91, 784)
            page = b.set(positions("test")[3], c)
            for t, img in enumerate([page[0], page[2], page[3]]):
                b.glyph(img, x + 96 + t * 196, y, 154, h if t == 1 else INK)
            b.text(x + 685, y, f"{delta[j]:+.3f}", 33, h, "bold", "mm")
    b.text(
        64,
        1210,
        "平均差は13書体のIoUの変化。見本のBIZ UD明朝 標準の1例と、平均の増減は一致しない場合がある。",
        25,
    )
    b.text(
        64,
        1262,
        "「ク」「め」など、斜めの線や交差が大きな割合を占める文字には改善の余地がある。",
        25,
        MUTED,
    )
    b.text(64, 1313, "比較　BIZ UDMincho   © 2022 The BIZ UDMincho Project Authors", 21, MUTED)
    b.finish(path)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    out = a.out or a.root / FOLDER
    main(a.root, out / "ribbons.png")
    cases(a.root, out / "ribbon-cases.png")

"""Typeset a reproducible comparison from the actual proof fonts."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from cap_book import Painting
from cap_graft import fresh
from cap_revise import Splice
from cap_survey import boundaries, find
from kana_data import positions, read, PANEL, index, files
from kana_fit import KANA
from panel_context import PLATES, read_json, write
from print_data import Face
from sources import ROOT, hash_of

PAPER = "#f5f1e7"
INK = "#1a2525"
PALE = "#d5cdbc"
TEAL = "#066555"
RED = "#bf4222"
GREY = "#61645e"
TEXT = "さりふかほを"
SCALE = 2


def sample(s, root, i):
    ref = PLATES["both"]
    images = read(root)[positions("test")[i], index(ref)]
    g, b, w = s.plan(ref, images)
    k = KANA.index("さ")
    shape, n = s.fit("さ", g[k], b[k], w, "separate")
    strip = Splice("さ", shape)
    v, r = strip.predict(s.artists["synth"], w["patches"])
    contacts = [
        (c, cap)
        for c, im in zip(ref, images, strict=True)
        if c in KANA
        for cap in find(boundaries(im))[1]
    ]
    focus = max(
        (j for j, item in enumerate(strip.slices) if item.base[1] < 55),
        key=lambda j: strip.slices[j].base[0],
    )
    cap = strip.slices[focus]
    source = [contacts[j] for _, j, _ in r[focus]["sources"]]
    assert all(c == "き" for c, _ in source)
    q = cap.ring
    new = fresh(strip.rings[q], strip.paths[q], cap, v[focus], 1.0)
    assert new is not None
    _, right, p = new
    from cap_graft import point

    end = point(strip.rings[q], right)[0]
    a = np.concatenate([p, np.concatenate([p[1:, :1], end[None, None]], 0)], 1)
    t = np.arange(16) / 16.0
    coeff = np.stack([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3], 1)
    changed = np.vstack([(coeff @ a).reshape(-1, 2), end])
    drawing, note = s.fit("さ", g[k], b[k], w, "form")
    recorded = read_json(root / "panel-test/both-caps" / f"both-form-{i:02}.json")["items"]
    target = next(v for v in recorded if v["char"] == "さ")
    assert target["accepted"] == note["accepted"] and focus in target["accepted"]
    return [z.local for _, z in source], cap.local, changed, r[focus]


def build(root, out):
    facefiles = files(root)
    w, h = 1580, 1280
    page = Image.new("RGB", (w * SCALE, h * SCALE), PAPER)
    pen = ImageDraw.Draw(page)

    def text(x, y, b, body, color=INK, font="Sans", weight="Regular", anchor="lm"):
        key = "Noto" + font + "CJK-" + weight
        f = ImageFont.truetype(str(facefiles[key]), b * SCALE, index=0)
        pen.text((SCALE * x, SCALE * y), body, font=f, fill=color, anchor=anchor)

    def line(x, y, a, b, color=PALE, width=1):
        pen.line((x * SCALE, y * SCALE, a * SCALE, b * SCALE), fill=color, width=width * SCALE)

    def glyph(reader, c, x, y, size, areas=(), color=INK):
        r = reader.draw(c)
        n = len(r)
        image = Image.new("RGB", (n, n), color)
        tone = ImageDraw.Draw(image)
        for poly, ink in areas:
            tone.polygon(list(map(tuple, (poly * (n / 128.0)).tolist())), fill=ink)
            tone.line(
                list(map(tuple, (poly * (n / 128.0)).tolist())), fill=ink, width=max(1, n // 150)
            )
        page.paste(image, ((x * SCALE) - n // 2, (y * SCALE) - n // 2), Image.fromarray(r))

    folder = root / "panel-test/both-caps"
    paths = {}

    def source(i, k, n):
        f = facefiles[PANEL["test"][i]] if k == "real" else folder / f"both-{k}-{i:02}.otf"
        paths[PANEL["test"][i] if k == "real" else f.name] = hash_of(f)
        return Face(f, n * SCALE)

    refs, old, new, attention = sample(Painting(root), root, 2)
    line(56, 46, 1524, 46, INK, 2)
    text(57, 83, 23, "moji   /   作字実験室      かなの筆端", TEAL, weight="Bold")
    text(1520, 83, 21, "BIZ UD明朝  太字      手本 32 字", GREY, anchor="rm")
    text(28, 164, 66, "「き」を見て「さ」を起こす", font="Serif", weight="Bold")
    text(
        60,
        243,
        25,
        "他のかなから横画の先を学ぶ。手本に「さ」は含めず、書き出したフォントで比べた。",
    )
    line(56, 291, 1524, 291, INK)
    labels = ["手本の一字", "筆端の調整前", "筆端の調整後", "実物で照合"]
    for j, (label, kind) in enumerate(
        zip(labels, ["real", "separate", "form", "real"], strict=True)
    ):
        x = 239 + 367 * j
        col = TEAL if j == 2 else INK
        text(x, 338, 27, label, col, weight="Bold", anchor="mm")
        if j:
            line(x - 183, 315, x - 183, 744)
        styles = [
            list(zip(refs, [RED, "#d56839", "#b08566"], strict=True)),
            [(old, RED)],
            [(new, TEAL)],
            [],
        ]
        glyph(source(2, kind, 304), "き" if j == 0 else "さ", x, 532, 304, styles[j])
        info = ["重みの上位 3 か所", "線を離す案を選択", "横画の右端に着目", "評価時にだけ参照"][j]
        text(x, 719, 22, info, col if j == 2 else GREY, anchor="mm")
    line(56, 772, 1524, 772, INK)
    hints = [("明朝  太字", 2), ("ゴシック  太字", 0)]
    for j, (name, i) in enumerate(hints):
        left = 56 + 750 * j
        text(left, 815, 23, name, TEAL, weight="Bold")
        for row, (kind, caption) in enumerate(
            [("separate", "調整前"), ("form", "調整後"), ("real", "実物")]
        ):
            y = 889 + row * 108
            text(
                left,
                y,
                21,
                caption,
                INK if row != 1 else TEAL,
                weight="Bold" if row == 1 else "Regular",
            )
            f = source(i, kind, 97)
            for col, c in enumerate(TEXT):
                glyph(f, c, left + 138 + col * 105, y, 97)
    line(790, 797, 790, 1156)
    line(56, 1182, 1524, 1182, INK)
    scores = "、".join(f"{100 * v:.1f}%" for _, _, v in attention["sources"])
    text(
        58,
        1227,
        20,
        f"横画の右端に対する注意重みは上位から {scores}。字形全体の正しさを表す確率ではない。",
        GREY,
    )
    text(1520, 1227, 18, "INK LAB    /    KANA", TEAL, weight="Bold", anchor="rm")
    out.parent.mkdir(exist_ok=True, parents=True)
    page.resize((w, h), Image.Resampling.LANCZOS).save(out, optimize=True)
    write(
        root / "tips/specimen.json",
        dict(
            sources=paths,
            letter="さ",
            witness="き",
            references=PLATES["both"],
            focus=attention,
            sha=hash_of(out),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/endings.png"))
    a = p.parse_args()
    build(a.root, a.out)

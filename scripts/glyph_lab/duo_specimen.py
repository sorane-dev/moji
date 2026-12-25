"""Build an offline typeset proof directly from both final Duo variable OTFs."""

import argparse
from base64 import b64encode
from html import escape
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
import uharfbuzz as hb

from pan_archive import LAB
from pan_font import WEIGHTS
from pan_package import guard
from pan_plan import digest, read
from pan_publish import VERSION
from pan_trace import mask

MJ = [
    ("MJ059399", 0x535A, 0xE010A),
    ("MJ059400", 0x535A, 0xE010B),
    ("MJ059401", 0x2B9E4, 0xE0102),
    ("MJ059402", 0x2B9E4, 0xE0103),
    ("MJ020851", 0x805A, 0xE0102),
    ("MJ058367", 0x805A, 0xE0104),
]
GJ = [
    ("GJ000009", 0x100008),
    ("GJ000122", 0x100079),
    ("GJ001567", 0x105881),
    ("GJ007799", 0x10DB2F),
    ("GJ008754", 0x10EDC7),
    ("GJ009419", 0x10FFFD),
]


class Proof:
    def __init__(self, stage, style, group):
        src = stage / "masters" / style / group
        recipe = read(src / "recipe.json")
        path = stage / "compiled" / style / (recipe["stem"] + "-VF.otf")
        guard(digest(path) == recipe["compiled"]["variable"], "unverified proof font")
        self.ft = ft.Face(str(path))
        self.hb = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        if group == "MJ":
            lines = (src / "Moji_Joho.tsv").read_text(encoding="utf-8").splitlines()[1:]
            self.ids = {(s, n): int(g) for s, n, g, _ in (line.split("\t") for line in lines)}
        else:
            lines = (src.parent / "sources.tsv").read_text(encoding="utf-8").splitlines()
            self.ids = {
                (a[2], a[4]): int(a[1]) for a in (line.split("\t") for line in lines) if a[0] == "GJ"
            }

    def line(self, text, size, weight, expected=None):
        self.hb.set_variations({"wght": weight})
        self.ft.set_var_design_coords([weight])
        b = hb.Buffer()
        b.add_str(text)
        b.guess_segment_properties()
        b.language = "ja"
        hb.shape(self.hb, b)
        scale = size / self.hb.face.upem
        guard(all(i.codepoint > 0 for i in b.glyph_infos), "missing specimen glyph")
        if expected is not None:
            guard([i.codepoint for i in b.glyph_infos] == [expected], "incorrect specimen glyph")
        pad = round(size * 0.1)
        advance = round(scale * sum(p.x_advance for p in b.glyph_positions))
        alpha = np.zeros((size + 2 * pad, advance + 2 * pad), np.uint8)
        pen = 0
        for info, pos in zip(b.glyph_infos, b.glyph_positions, strict=True):
            ink, x, y = mask(self.ft, info.codepoint, size, native=True)
            left = pad + x + round((pen + pos.x_offset) * scale)
            top = pad + y - round(pos.y_offset * scale)
            target = alpha[top : top + ink.shape[0], left : left + ink.shape[1]]
            guard(left >= 0 and top >= 0 and target.shape == ink.shape, "clipped specimen")
            np.maximum(target, ink, out=target)
            pen += pos.x_advance
        rgba = np.empty((*alpha.shape, 4), np.uint8)
        rgba[:, :, :3] = [37, 35, 24]
        rgba[:, :, 3] = alpha
        ok, png = cv2.imencode(".png", rgba, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        guard(ok, "no raster")
        return "data:image/png;base64," + b64encode(png).decode("ascii")

    def row(self, samples, weight):
        cards = []
        for label, *codes in samples:
            sequence = " ".join(f"U+{code:04X}" for code in codes)
            gid = self.ids[(sequence, label)]
            src = self.line("".join(map(chr, codes)), 240, weight, gid)
            cards.append(
                f'<figure><img alt="{label}" src="{src}"><figcaption>{label}<br><small>{sequence}</small></figcaption></figure>'
            )
        return "".join(cards)


def specimen(stage):
    mj, gj = Proof(stage, "Duo", "MJ"), Proof(stage, "Mincho", "GJ")
    title = "文選明朝"
    text = "夜が明ける。波の向こうに、島の緑が見えた。"
    panels, inputs, labels = [], [], []
    for w, name in WEIGHTS.items():
        checked = " checked" if w == 400 else ""
        inputs.append(
            f'<input type="radio" id="w{w}" name="weight" value="{w}" aria-label="{w} {name}"{checked}>'
        )
        labels.append(f'<label for="w{w}">{w} <span>{name}</span></label>')
        panels.append(f"""<article id="p{w}">
<header><h1><img src="{mj.line(title, 360, w)}" alt="{title}"></h1>
<div><b>{w}</b><span>{name}</span></div></header>
<img class="prose" src="{mj.line(text, 112, w)}" alt="{escape(text)}">
<section><h2><span>MJ</span>　異体字の比較</h2><div class="row">{mj.row(MJ, w)}</div></section>
<section><h2><span>GJ</span>　行政事務標準文字</h2><div class="row">{gj.row(GJ, w)}</div></section>
</article>""")
    page = (LAB / "duo_specimen.html").read_text(encoding="utf-8")
    css = "".join(
        f"#w{w}:checked ~ #p{w}{{display:block}}"
        f"#w{w}:checked ~ nav label[for=w{w}]{{color:#fff;background:#172624}}"
        f"#w{w}:focus-visible ~ nav label[for=w{w}]{{outline:3px solid #be4423}}"
        for w in WEIGHTS
    )
    for key, data in {
        "VERSION": VERSION,
        "CSS": css,
        "INPUTS": "".join(inputs),
        "LABELS": "".join(labels),
        "PANELS": "".join(panels),
    }.items():
        page = page.replace("__" + key + "__", data)
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", type=Path)
    parser.add_argument("out", type=Path)
    opts = parser.parse_args()
    opts.out.write_text(specimen(opts.stage), encoding="utf-8")

"""Proof an entire vertical block as an opt-in OpenType ligature.

The source string remains unchanged. 'vert' selects individual vertical
glyphs. Only the latter participate in 'dlig'. Style sets preserve optional
alternative blocks with their own vertical advances. No private use encoding.
"""

from collections import defaultdict
from ctypes import string_at
from io import BytesIO
from hashlib import sha256

import cv2
import freetype as ft
import numpy as np
import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph

from fontout import ttf_glyph, TIMESTAMP, name_for, svg_path
from mask_vector import curves, glyph

ASC = 880
NOTICE = "Generated specimens. Source: Soan dataset (Tarin Clanuwat / CODH), Tsurezuregusa, National Diet Library, Japan. CC BY 4.0. https://codh.rois.ac.jp/soan/dataset/"
SOURCE = "『そあん（soan）データセット』（カラーヌワット・タリン／CODH作成）。『徒然草』国立国会図書館蔵。CC BY 4.0。旧版から学習し、画像を生成・輪郭化。生成字は史料ではありません。"
URL = "https://creativecommons.org/licenses/by/4.0/"


def shape(ink, body, detail=1.0, threshold=106):
    h, w = ink.shape
    if 64 != w or h not in (64, 128, 192):
        raise ValueError("64画素ごとの縦組を指定してください")
    boost = cv2.resize(ink, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    # Expose one fixed cutoff. Remove tiny isolated specks, not components
    # because they are disconnected, and keep intentional interior white.
    zone = (boost >= threshold).astype("uint8")
    _, labels, areas, _ = cv2.connectedComponentsWithStats(zone, connectivity=8)
    bad = areas[:, cv2.CC_STAT_AREA] < 7
    bad[0] = False
    boost[bad[labels]] = 0
    mask = np.clip(boost.astype("float32") + (127.5 - threshold), 0, 255).round().astype("uint8")
    rings = curves(mask, scale=detail)
    # Scale only the vertical dimension, reserving a narrow safety margin.
    for q in rings:
        q[:, 0] = q[:, 0] * 0.98 + 10
        q[:, 1] = q[:, 1] * (body * 1000.0 - 24.0) / (h * 1000.0 / w) + 12
    return glyph(rings)


def designate(rows):
    groups = defaultdict(list)
    for item in rows:
        text = item["text"]
        index = len(groups[text])
        if index > 19:
            raise ValueError("字母候補は入力あたり20個までです")
        name = "blk" + ".".join(f"{ord(c):X}" for c in text)
        if len(name) > 54:
            name = "long" + sha256(text.encode()).hexdigest()[:24]
        item["glyph"] = name + f".{index + 1}"
        if len(text) == 1 and not index:
            item["glyph"] = name_for(ord(text))
        item["set"] = f"ss{index:02d}" if index else ""
        groups[text].append(item)
    for text in groups:
        if not all(c in groups for c in text):
            raise ValueError("単字の代替を用意してください")
    return groups


def font(
    rows,
    title="Ink Lab Sorts",
    detail=1.0,
    threshold=106,
    opsize=None,
    gain=None,
    *,
    limit=3,
    credit=NOTICE,
    url=URL,
):
    variable = {}
    if opsize:
        import optical

        if gain is None:
            gain = optical.LIMIT
        title += " Optical"
    groups = designate(rows)
    b = FontBuilder(1000, isTTF=True)
    b.font.recalcTimestamp = False
    b.font["head"].created = b.font["head"].modified = TIMESTAMP
    tables = {".notdef": Glyph(), "space": Glyph()}
    hm = {".notdef": (1000, 0), "space": (500, 0)}
    vm = {".notdef": (1000, 0), "space": (1000, 0)}
    cmap = {32: "space"}
    code = ["languagesystem DFLT dflt;", "languagesystem kana dflt;", "languagesystem hani dflt;"]
    vert = []
    lig = []
    variants = defaultdict(list)
    for text, forms in sorted(groups.items(), key=lambda p: (-len(p[0]), p[0])):
        if not 1 <= len(text) <= limit or (
            len(text) > 3 and any("_master" not in r for r in forms)
        ):
            raise ValueError(f"1〜{limit}字の活字と長い列の輪郭を指定してください")
        for j, item in enumerate(forms):
            name = item["glyph"]
            nodes = item.get("_master")
            if nodes is None:
                nodes = shape(item["ink"], item["body"], detail, threshold)
            if opsize:
                nodes, variable[name] = optical.versions(nodes, opsize, gain)
            ink = ttf_glyph(*nodes, long_line=len(text) > 3)
            tables[name] = ink
            item["svg"] = svg_path(*nodes)
            hm[name] = (1000, round(float(nodes[0][:, 0].min())))
            vm[name] = (
                item.get("advance", item["body"] * 1000),
                ASC - round(float(nodes[0][:, 1].max())),
            )
            if j:
                source = forms[0]["glyph"] + (".v" if len(text) == 1 else "")
                variants[item["set"]].append(f"sub {source} by {name};")
            elif len(text) == 1:
                cmap[ord(text)] = name
                vertical = name + ".v"
                tables[vertical] = ink
                if opsize:
                    variable[vertical] = variable[name]
                hm[vertical] = hm[name]
                vm[vertical] = vm[name]
                vert.append(f"sub {name} by {vertical};")
            else:
                seq = " ".join(name_for(ord(c)) + ".v" for c in text)
                lig.append(f"sub {seq} by {name};")
    for tag, rules in [("vert", vert), ("dlig", lig), *sorted(variants.items())]:
        if rules:
            code += ["feature " + tag + " {", *rules, "} " + tag + ";"]
    b.setupGlyphOrder(list(tables))
    b.setupCharacterMap(cmap)
    b.setupGlyf(tables)
    b.setupHorizontalMetrics(hm)
    b.setupHorizontalHeader(ascent=ASC, descent=ASC - 1000, lineGap=0)
    b.setupVerticalMetrics(vm)
    b.setupVerticalHeader(ascent=500, descent=-500, lineGap=0)
    post = title.replace(" ", "") + "-Regular"
    b.setupNameTable(
        dict(
            familyName=title,
            styleName="Regular",
            fullName=title + " Regular",
            psName=post,
            uniqueFontIdentifier=post + "-0.100",
            version="Version 0.100",
            description="Experimental generated type. Vertical Japanese, opt in with dlig. Review each character.",
            licenseDescription=credit,
            licenseInfoURL=url,
        )
    )
    b.setupOS2(
        version=4,
        sTypoAscender=ASC,
        sTypoDescender=ASC - 1000,
        sTypoLineGap=0,
        fsType=0,
        usWinAscent=1000,
        usWinDescent=max(200, -b.font["head"].yMin),
        fsSelection=192,
        achVendID="NONE",
    )
    b.setupPost()
    b.setupMaxp()
    features = "\n".join(code) + "\n"
    addOpenTypeFeaturesFromString(b.font, features)
    if opsize:
        optical.attach(b, variable)
    out = BytesIO()
    b.save(out)
    return out.getvalue(), features


def run(blob, text, vertical=True, join=True, variant="", script=None, opsz=None):
    face = hb.Face(blob)
    f = hb.Font(face)
    f.scale = (face.upem, face.upem)
    if opsz is not None:
        f.set_variations({"opsz": float(opsz)})
    buf = hb.Buffer()
    buf.add_str(text)
    buf.direction = "ttb" if vertical else "ltr"
    buf.language = "ja"
    if script:
        buf.script = script
    buf.guess_segment_properties()
    settings = {"dlig": int(join)}
    if variant:
        settings[variant] = 1
    hb.shape(f, buf, settings)
    return [
        dict(
            gid=i.codepoint,
            name=f.glyph_to_string(i.codepoint),
            cluster=i.cluster,
            x=p.x_offset,
            y=p.y_offset,
            dx=p.x_advance,
            dy=p.y_advance,
        )
        for i, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def verify(blob, rows):
    with TTFont(BytesIO(blob), recalcTimestamp=False) as f:
        assert all(k in f for k in ["GSUB", "vmtx", "vhea", "glyf"])
        single = {
            row["text"]: row["glyph"] for row in rows if len(row["text"]) == 1 and not row["set"]
        }
        result = []
        for row in rows:
            text = row["text"]
            separate = run(blob, text, join=False)
            flat = run(blob, text, False, variant=row["set"])
            joined = run(blob, text, variant=row["set"])
            expected = row["glyph"] + (".v" if len(text) == 1 and not row["set"] else "")
            if len(joined) != 1 or joined[0]["name"] != expected:
                raise ValueError((text, expected, joined))
            assert len(separate) == len(flat) == len(text) and [v["name"] for v in flat] == [
                single[c] for c in text
            ]
            assert [v["name"] for v in separate] == [single[c] + ".v" for c in text]
            assert all(v["dx"] == 1000 and v["dy"] == 0 for v in flat)
            g = joined[0]
            assert (
                g["dy"] == -row.get("advance", 1000 * row["body"])
                and g["dx"] == 0
                and g["x"] == -500
                and g["y"] == -ASC
            ), (text, g)
            assert f.getGlyphID(expected) == g["gid"]
            result.append(
                dict(
                    text=text, vertical=joined, apart=separate, horizontal=flat, feature=row["set"]
                )
            )
    return result


def proof(blob, text, pixels=128, join=True, variant="", opsz=None, phase=(0.0, 0.0)):
    rows = run(blob, text, join=join, variant=variant, opsz=opsz)
    n = round(-sum(r["dy"] for r in rows) * pixels / 1000)
    x = pixels * 0.5
    y = 0
    face = ft.Face.from_bytes(blob)
    if opsz is not None:
        face.set_var_design_coords([float(opsz)])
    face.set_pixel_sizes(0, pixels)
    if phase != (0.0, 0.0):
        face.set_transform(
            ft.Matrix(65536, 0, 0, 65536), ft.Vector(round(phase[0] * 64), -round(phase[1] * 64))
        )
    out = np.zeros((n, pixels), "uint8")
    for g in rows:
        if not g["gid"]:
            raise ValueError("試作にない字です")
        face.load_glyph(
            g["gid"],
            ft.FT_LOAD_RENDER
            | ft.FT_LOAD_NO_HINTING
            | ft.FT_LOAD_NO_AUTOHINT
            | ft.FT_LOAD_NO_BITMAP,
        )
        stamp = face.glyph
        bm = stamp.bitmap
        h, w, p = bm.rows, bm.width, bm.pitch
        if w and h:
            layer = np.frombuffer(string_at(bm._FT_Bitmap.buffer, h * p), np.uint8).reshape(h, p)[
                :, :w
            ]
            dx = round(x + g["x"] * pixels / 1000) + stamp.bitmap_left
            dy = round(y - g["y"] * pixels / 1000) - stamp.bitmap_top
            a, b = max(0, dx), max(0, dy)
            c, d = min(pixels, dx + w), min(n, dy + h)
            if c > a and d > b:
                r = out[b:d, a:c]
                np.maximum(r, layer[b - dy : d - dy, a - dx : c - dx], out=r)
        x += g["dx"] * pixels / 1000
        y -= g["dy"] * pixels / 1000
    return out

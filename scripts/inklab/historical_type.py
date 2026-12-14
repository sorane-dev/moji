"""Encode generated historical characters, variants and repeated impressions.
The default character map never changes the encoded spelling.
"""

from collections import defaultdict
from io import BytesIO
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph
import freetype
import numpy as np
import uharfbuzz as hb

from fontout import ttf_glyph, TIMESTAMP, name_for, svg_path
from mask_vector import svg_document
from sorts_font import shape

LICENSE = "https://creativecommons.org/licenses/by-sa/4.0/"
SOURCE = (
    "『日本古典籍くずし字データセット』（国文研ほか所蔵／CODH加工）https://doi.org/10.20676/00000340　CC BY-SA 4.0 "
    + LICENSE
)
CHANGE = "学習用の切り抜きから新しい候補を生成し、濃淡から輪郭を推定しました。生成字は史料の復刻ではありません。要校正。"


def variant_tag(sound):
    # Follow the same substitution numbering as the modern kana specimens.
    from kana_data import HIRA, KATA

    return f"cv{(HIRA + KATA + 'ゐゑ').index(sound) + 1:02}"


def layout(rows):
    grouped = defaultdict(list)
    for item in rows:
        c = item["char"]
        if len(c) != 1 or c.isspace():
            raise ValueError("一つの符号位置を指定してください")
        k = len(grouped[c])
        if k > 19:
            raise ValueError("印字の違いは20種までです")
        item["glyph"] = name_for(ord(c)) + (f".alt{k}" if k else "")
        item["set"] = f"ss{k:02d}" if k else ""
        item["index"] = k
        grouped[c].append(item)
    cv = defaultdict(list)
    for c, group in grouped.items():
        base = group[0].get("sound", c)
        if base == c or base not in grouped:
            continue
        cv[base].append(c)
    features = []
    for c, alts in sorted(cv.items()):
        alts.sort()
        tag = variant_tag(c)
        names = " ".join(grouped[u][0]["glyph"] for u in alts)
        src = grouped[c][0]["glyph"]
        features.append((tag, [f"sub {src} from [{names}];"]))
        for i, u in enumerate(alts, 1):
            for item in grouped[u]:
                item["cv"] = tag
                item["value"] = i
    code = ["languagesystem DFLT dflt;", "languagesystem kana dflt;", "languagesystem hani dflt;"]
    if features:
        code += ["feature aalt {", *[f"feature {tag};" for tag, ops in features], "} aalt;"]
    for k in range(1, max(map(len, grouped.values()))):
        ops = [
            f"sub {group[0]['glyph']} by {group[k]['glyph']};"
            for group in grouped.values()
            if len(group) > k
        ]
        features.append((f"ss{k:02d}", ops))
    for tag, rules in features:
        code.extend([f"feature {tag} {{", *rules, f"}} {tag};"])
    return grouped, "\n".join(code) + "\n"


def build(rows, title, credit, detail=1.0, threshold=112):
    if not rows:
        raise ValueError("一字以上を指定してください")
    if not 0.5 <= detail <= 2 or not 50 <= threshold <= 190:
        raise ValueError("輪郭を取る値の範囲を確認してください")
    groups, code = layout(rows)
    b = FontBuilder(1000, isTTF=True)
    b.font.recalcTimestamp = False
    b.font["head"].created = b.font["head"].modified = TIMESTAMP
    cmap = {32: "space", **{ord(u): g[0]["glyph"] for u, g in groups.items()}}
    glyphs = {".notdef": Glyph(), "space": Glyph()}
    hm = {".notdef": (1000, 0), "space": (500, 0)}
    vm = {".notdef": (1000, 0), "space": (1000, 0)}
    for row in rows:
        name = row["glyph"]
        nodes = shape(row["ink"], 1, detail, threshold)
        glyphs[name] = ttf_glyph(*nodes)
        row["svg"] = svg_path(*nodes)
        row["points"] = len(nodes[0])
        hm[name] = (1000, round(float(nodes[0][:, 0].min())))
        vm[name] = (1000, 880 - round(float(nodes[0][:, 1].max())))
    b.setupGlyphOrder(list(glyphs))
    b.setupCharacterMap(cmap)
    b.setupGlyf(glyphs)
    b.setupHorizontalMetrics(hm)
    b.setupHorizontalHeader(ascent=880, descent=-120, lineGap=0)
    b.setupVerticalMetrics(vm)
    b.setupVerticalHeader(ascent=500, descent=-500, lineGap=0)
    post = title.replace(" ", "") + "-Regular"
    b.setupNameTable(
        dict(
            familyName=title,
            styleName="Regular",
            fullName=title + " Regular",
            psName=post,
            uniqueFontIdentifier=post + "-0.101",
            version="Version 0.101",
            description="Generated study. Check spelling and outlines before use. " + CHANGE,
            licenseDescription=credit,
            licenseInfoURL=LICENSE,
        )
    )
    b.setupOS2(
        version=4,
        sTypoAscender=880,
        sTypoDescender=-120,
        sTypoLineGap=0,
        fsType=0,
        usWinAscent=1100,
        usWinDescent=280,
        fsSelection=192,
        achVendID="NONE",
    )
    b.setupPost()
    b.setupMaxp()
    if "feature " in code:
        addOpenTypeFeaturesFromString(b.font, code)
    out = BytesIO()
    b.save(out)
    return out.getvalue(), code


def shape_one(font, c, features, vertical):
    buf = hb.Buffer()
    buf.add_str(c)
    buf.direction = "ttb" if vertical else "ltr"
    buf.language = "ja"
    buf.guess_segment_properties()
    hb.shape(font, buf, features)
    if len(buf.glyph_infos) != 1:
        raise AssertionError("incorrect clustering")
    p = buf.glyph_positions[0]
    info = buf.glyph_infos[0]
    if vertical:
        assert (p.x_advance, p.y_advance, p.x_offset, p.y_offset) == (0, -1000, -500, -880)
    else:
        assert (p.x_advance, p.y_advance) == (1000, 0)
    return info.codepoint


def verify(blob, rows):
    font = hb.Font(hb.Face(blob))
    font.scale = (1000, 1000)
    with TTFont(BytesIO(blob), recalcTimestamp=False) as f:
        assert f["name"].getDebugName(14) == LICENSE
        for row in rows:
            gid = f.getGlyphID(row["glyph"])
            row["gid"] = gid
            cfg = {row["set"]: 1} if row["set"] else {}
            for tt in (False, True):
                assert shape_one(font, row["char"], cfg, tt) == gid
                if "cv" in row:
                    src = row["sound"]
                    forms = {row["cv"]: row["value"], **cfg}
                    assert shape_one(font, src, forms, tt) == gid, (row["glyph"], src, forms)
            if not row["set"]:
                assert f.getBestCmap()[ord(row["char"])] == row["glyph"]


def raster(blob, rows, size):
    face = freetype.Face(BytesIO(blob))
    face.set_pixel_sizes(size, size)
    page = np.zeros((len(rows), size, size), "uint8")
    for item, out in zip(rows, page, strict=True):
        face.load_glyph(item["gid"], freetype.FT_LOAD_RENDER | freetype.FT_LOAD_NO_HINTING)
        g = face.glyph
        w, h = g.bitmap.width, g.bitmap.rows
        if not w or not h:
            raise ValueError("書き出した候補が空白です")
        ink = np.array(g.bitmap.buffer, "uint8").reshape(h, g.bitmap.pitch)[:, :w]
        x = g.bitmap_left
        y = round(0.88 * size) - g.bitmap_top
        x0, y0, x1, y1 = max(0, x), max(0, y), min(size, x + w), min(size, y + h)
        if x1 <= x0 or y1 <= y0:
            raise ValueError("紙面の外に出た候補があります")
        out[y0:y1, x0:x1] = ink[y0 - y : y1 - y, x0 - x : x1 - x]
    return page


def emit(path, rows, title, credit, detail, threshold):
    from draft import sheet

    out = Path(path)
    blob, rules = build(rows, title, credit, detail, threshold)
    verify(blob, rows)
    name = title.replace(" ", "") + ".ttf"
    (out / name).write_bytes(blob)
    (out / "features.fea").write_text(rules)
    (out / "SOURCE.txt").write_text(credit + "\n" + CHANGE + "\n")
    raw = np.stack([item["ink"] for item in rows])
    sheet(out, "ink", raw, 8)
    sheet(out, "proof-32", raster(blob, rows, 32), 8)
    proof = raster(blob, rows, 128)
    sheet(out, "proof-128", proof, 8)
    sampled = proof.reshape(len(rows), 64, 2, 64, 2).mean((2, 4)) >= 128
    values = []
    for item, src, painted in zip(rows, raw >= 128, sampled, strict=True):
        record = {k: v for k, v in item.items() if k not in ("svg", "ink")}
        record["reprint"] = round(float((src & painted).sum() / max(1, (src | painted).sum())), 6)
        file = item["glyph"] + ".svg"
        record["file"] = file
        (out / file).write_text(svg_document([item["svg"]], item["char"], credit + " " + CHANGE))
        values.append(record)
    return dict(font=name, values=values, notice=credit, detail=detail, threshold=threshold)

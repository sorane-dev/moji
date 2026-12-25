"""Show the lowest-overlap 128px samples as actual glyphs from both OTCs.

Run on the source archive's per-GID tables. Only direct, distinct encoded
ideographs (including UVS) are eligible in MJ and EX. Scan the entire
integer weight grid for GJ and the normal six QA weights for MJ and EX.
"""

import argparse
import ctypes
from io import BytesIO
from pathlib import Path

import freetype as ft
import numpy as np
from arc_build import GROUPS, SOURCE
from arc_examples import labels
from arc_gj import AXIS
from arc_pango import roster
from compact_choose import WEIGHTS
from fit_roster import require
from pan_plan import digest, read


def minimum(path, ids, weights, gj):
    # Keep the same tie rule used in gj.json and the browser. Rows
    # start at GID 2 for the GJ scan, GID 0 for ordinary measurements.
    with path.open(encoding="ascii") as stream:
        header = stream.readline().split()
        columns = [header.index(str(w) if gj else f"px128-w{w}") for w in weights]
        data = np.loadtxt(stream, usecols=[0, *columns], dtype=np.int32, ndmin=2)
    require(np.array_equal(data[:, 0], np.arange(len(data)) + (2 if gj else 0)), "unexpected GID order")
    ids = np.array(sorted(ids), dtype=int)
    at = ids - (2 if gj else 0)
    require(len(at) > 0 and at.min() >= 0 and at.max() < len(data), "unknown glyph")
    values = data[at, 1:].T
    require((values > 0).all() and (values <= 65534).all(), "missing overlap")
    i, j = np.unravel_index(values.argmin(), values.shape)
    return int(ids[j]), int(weights[i]), int(values[i, j])


def examples(style, old, font, qa, sources):
    proof = read(qa / "examples.json")
    results = read(qa / "gj.json")
    require(
        proof["sha256"] == results["sha256"] == digest(font)
        and results["source"] == SOURCE[style] == digest(old),
        "wrong comparison pair",
    )
    mapping = labels(font)
    numbers = {ord(c): code for code, c in roster(sources, style)[0].items()}
    for i, g in enumerate(GROUPS):
        seq = mapping[g]
        if g == "GJ":
            require(len(seq) == len(numbers) == 9420, "expected entire GJ set")
            row = results["sizes"]["128"]
            path = qa / "GJ-axis-128.tsv"
            require(digest(path) == row["table"], "GJ scan changed")
            gid, w, score = minimum(path, seq, AXIS, True)
            require(
                (gid, w) == (row["all"]["worst_gid"], row["all"]["worst_wght"]), "inconsistent GJ ranking"
            )
        else:
            ids = [k for k, s in seq.items() if 0x3400 <= s[0] <= 0x9FFF or 0x20000 <= s[0] <= 0x3FFFF]
            path = qa / f"{g}-overlap.tsv"
            require(digest(path) == proof["tables"][g]["sha256"], "overlap data changed")
            gid, w, score = minimum(path, ids, WEIGHTS, False)
        name = numbers[seq[gid][0]] if g == "GJ" else " ".join(f"U+{u:04X}" for u in seq[gid])
        yield i, g, name, gid, w, score


def bitmap(face, gid):
    face.load_glyph(gid, ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER)
    slot = face.glyph
    b = slot.bitmap
    require(b.pitch == b.width and b.pixel_mode == ft.FT_PIXEL_MODE_GRAY, "wrong pixel mode")
    raw = ctypes.string_at(b._FT_Bitmap.buffer, b.width * b.rows)
    return slot.bitmap_left, slot.bitmap_top, np.frombuffer(raw, dtype="u1").reshape(b.rows, b.width)


def render(face, gid, w, px):
    face.set_var_design_coords([w])
    face.set_pixel_sizes(0, px)
    top = (88 * px + 50) // 100
    raw = (top * 100 - 88 * px) * 64
    dy = (abs(raw) + 50) // 100 * (1 if raw >= 0 else -1)
    face.set_transform(ft.Matrix(65536, 0, 0, 65536), ft.Vector(0, dy))
    left, asc, pixels = bitmap(face, gid)
    height, width = pixels.shape
    # A margin keeps all ink, including sidebearings outside the em box.
    cell = np.zeros((px + 32, px + 32), dtype="i4")
    x, y = 16 + left, 16 + top - asc
    require(x >= 0 and y >= 0 and width + x <= len(cell) and height + y <= len(cell), "clipped sample")
    cell[y : y + height, x : x + width] = pixels
    return cell


def sheet(style, old, font, qa, sources):
    from PIL import Image

    width, height = 1552, 1024
    ink = (19, 43, 45)
    muted = (56, 83, 81)
    red = (165, 50, 20)
    blue = (19, 89, 153)
    image = np.full((height, width, 3), [251, 250, 246], dtype="u1")
    label_face = ft.Face(str(font), index=0)

    def paint(x, y, mask, color):
        h, b = mask.shape
        require(x >= 0 and y >= 0 and x + b <= width and y + h <= height, "invalid layout")
        box = image[y : y + h, x : x + b]
        a = mask.astype(np.int32)[:, :, None]
        box[:] = (box * (255 - a) + np.array(color) * a + 127) // 255

    def text(x, y, words, px, w=400, color=ink, center=False, limit=width - 45):
        label_face.set_var_design_coords([w])
        label_face.set_pixel_sizes(0, px)
        glyphs = []
        for ch in words:
            gid = label_face.get_char_index(ord(ch))
            require(gid != 0, "missing character " + repr(ch))
            l, t, mask = bitmap(label_face, gid)
            glyphs.append((l, t, mask, (label_face.glyph.advance.x + 32) // 64))
        if center:
            x -= sum(g[-1] for g in glyphs) // 2
        for left, top, mask, adv in glyphs:
            require(x + left + mask.shape[1] <= limit, f"label too wide: {words}")
            paint(x + left, y - top, mask, color)
            x += adv

    def rule(y, main=False):
        image[y : y + (2 if main else 1), 52 : width - 52] = ink if main else (195, 207, 198)

    title = "文選明朝" if style == "Mincho" else "文選ゴシック"
    text(52, 83, title, 55, 540, limit=407)
    text(452, 80, "軽量化で差が大きかった字", 36, 500, color=red)
    text(1204, 76, "広域版　／　128 px", 27, 440, color=muted)
    rule(119, True)
    text(52, 174, "収録面・太さ・重なり率", 24, 500, color=muted, limit=404)
    for x, name in (
        (495, "旧版  v0.10.0"),
        (753, "軽量版  v0.12.0"),
        (1011, "濃度差 × 5"),
        (1342, "24 pxと48 px"),
    ):
        text(x, 174, name, 25, 500, color=muted, center=True)
    image[203:875, 52 : width - 52] = 255
    for i, g, name, gid, w, score in examples(style, old, font, qa, sources):
        y = 203 + 224 * i
        center = y + 112
        if i:
            rule(y)
        text(74, y + 60, g, 34, 600, color=red)
        text(160, y + 58, "GID " + str(gid), 26, 450, color=muted, limit=400)
        text(74, y + 103, name, 25, 500, limit=397)
        text(74, y + 146, "太さ " + str(w), 24, 400, limit=394)
        text(74, y + 187, f"IoU  {score / 65534:.6f}", 24, 400, color=muted, limit=394)
        faces = [ft.Face(str(p), index=i) for p in (old, font)]
        before, after = (render(f, gid, w, 128) for f in faces)
        union = int(np.maximum(before, after).sum())
        overlap = int(np.minimum(before, after).sum())
        require(
            union and (2 * 65534 * overlap + union) // (2 * union) == score, "rendering differs from QA"
        )
        for x, mask in [(495, before), (753, after)]:
            paint(x - 80, center - 80, mask, ink)
        delta = (after - before) * 5
        paint(1011 - 80, center - 80, (-delta).clip(0, 255), blue)
        paint(1011 - 80, center - 80, delta.clip(0, 255), red)
        for x, face, version in [(1278, faces[0], "旧版"), (1406, faces[1], "軽量版")]:
            for size, line in [(24, y + 47), (48, y + 116)]:
                radius = size // 2 + 16
                paint(x - radius, line - radius, render(face, gid, w, size), ink)
            text(x, y + 190, version, 20, 420, color=muted, center=True)
    rule(876, True)
    text(53, 925, "青は旧版の方が濃い部分", 23, 510, blue, limit=350)
    text(372, 925, "朱は軽量版の方が濃い部分", 23, 510, red, limit=711)
    text(729, 925, "各面で128 pxの重なり率が最も低かった例です。", 23, 430)
    text(
        53,
        977,
        "MJ・EXは直接指定できる漢字の6ウェイト、GJは全9,420字の太さ300〜700を1刻みで比較。補正なし。",
        22,
        420,
        color=muted,
    )
    buffer = BytesIO()
    Image.fromarray(image).save(buffer, format="PNG")
    return buffer.getvalue()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("style", choices=SOURCE)
    for key in ("old", "font", "qa", "sources", "output"):
        cli.add_argument(key, type=Path)
    a = cli.parse_args()
    a.output.write_bytes(sheet(a.style, a.old, a.font, a.qa, a.sources))

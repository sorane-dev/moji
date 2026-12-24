"""Render the two v0.11.0 Duo fonts as a native-size FreeType specimen.

Optional. This makes an illustration for the hinting note and is separate
from the Pan-CJK build. Inspect at one image pixel per device pixel.
"""

import argparse
import ctypes
from pathlib import Path

import freetype as ft
import numpy as np
from arc_duo_study import DUO
from fit_roster import require
from pan_plan import digest
from PIL import Image

INK = (19, 43, 45)
MUTED = (56, 83, 81)
ACCENT = (158, 52, 23)
RULE = (194, 204, 196)
WHITE = (255, 255, 255)
NONE = ft.FT_LOAD_NO_HINTING
AUTO = ft.FT_LOAD_FORCE_AUTOHINT
NATIVE = ft.FT_LOAD_NO_AUTOHINT
TARGETS = (NONE, AUTO, NATIVE)
LEFT, RIGHT = 9618, 59730


def proof(compact, screen, out):
    for name, p in [("Compact", compact), ("Screen", screen)]:
        require(digest(p) == DUO[name], "wrong Duo edition")
    fonts = [ft.Face(str(font)) for font in (compact, screen)]
    width, height = 1592, 1112
    matrix = np.empty((height, width, 3), dtype=np.uint8)
    matrix[:] = (251, 250, 246)

    def rule(y, strong=False):
        matrix[y : y + (2 if strong else 1), 54 : width - 54] = INK if strong else RULE

    def mask(face, gid, mode):
        face.load_glyph(gid, mode | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER)
        slot = face.glyph
        b = slot.bitmap
        require(b.pitch == b.width and b.pixel_mode == ft.FT_PIXEL_MODE_GRAY, "bitmap")
        raw = ctypes.string_at(b._FT_Bitmap.buffer, b.width * b.rows)
        return slot.bitmap_left, slot.bitmap_top, np.frombuffer(raw, dtype="u1").reshape(b.rows, b.width)

    def draw(x, y, text, px, weight=400, mode=NONE, color=INK, limit=width - 53):
        f = fonts[int(mode == NATIVE)]
        f.set_var_design_coords([weight])
        f.set_pixel_sizes(0, px)
        for c in text:
            gid = c if isinstance(c, int) else f.get_char_index(ord(c))
            require(gid and gid > 0, "missing character " + repr(c))
            dx, dy, a = mask(f, gid, mode)
            i = x + dx
            j = y - dy
            require(
                i >= 0 and j >= 0 and i + a.shape[1] <= limit and j + a.shape[0] <= height,
                f"specimen layout {str(text)} at {x},{y}",
            )
            target = matrix[j : j + a.shape[0], i : i + a.shape[1]]
            alpha = a.astype(np.int32)[:, :, None]
            target[:] = (target * (255 - alpha) + np.asarray(color) * alpha + 127) // 255
            x += round(f.glyph.advance.x / 64)
        return x

    draw(56, 63, "文選明朝　／　Duo　 v0.11.0", 26, 560, color=ACCENT)
    draw(53, 137, "小さな文字とヒントの効果", 54, 570)
    draw(1078, 70, "FreeType " + ".".join(str(v) for v in ft.version()), 24, 480, color=MUTED)
    draw(1078, 118, "実ピクセル表示　・　太さ 400", 25, 470, color=MUTED)
    rule(169, True)
    starts = (206, 655, 1104)
    draw(57, 222, "大きさ", 24, 550, color=MUTED)
    for x, head in zip(starts, ("補正なし", "自動補正  Normal", "画面版のヒント"), strict=True):
        draw(x, 222, head, 29, 560)
    matrix[251:681, 54 : width - 54] = WHITE
    for y, px, s in [
        (296, 16, "齋藤、葛飾、渡邊、直樹。戸籍の氏名を確認する。"),
        (365, 24, "齋藤、葛飾、渡邊。氏名の確認。"),
        (443, 32, "齋藤、葛飾、渡邊、直樹"),
        (538, 48, "齋藤葛飾渡邊直樹"),
        (645, 64, "齋藤葛飾渡邊"),
    ]:
        draw(67, y, size_label(px), 23, 530, color=ACCENT)
        for x, mode in zip(starts, TARGETS, strict=True):
            draw(x, y, s, px, mode=mode, limit=x + 423)
        if px != 64:
            rule(y + 25)
    rule(695, True)
    draw(55, 762, "「博」の異体字を見分ける", 36, 560)
    draw(85, 942, [LEFT, RIGHT], 143)
    draw(77, 992, "U+E0106　　 U+E0105", 25, 480, color=MUTED)
    for x, head in zip(
        (519, 753, 1014, 1260), ("描画サイズ", "補正なし", "自動補正", "画面版"), strict=True
    ):
        draw(x, 815, head, 24, 560, color=MUTED)
    for y, px in [(873, 12), (929, 14), (985, 16)]:
        draw(519, y, size_label(px), 25, 500)
        for x, mode in zip((753, 1014, 1260), TARGETS, strict=True):
            f = fonts[int(mode == NATIVE)]
            f.set_var_design_coords([400])
            f.set_pixel_sizes(0, px)
            row = np.zeros((2, px + 10, px + 10), dtype=np.int16)
            for j, gid in enumerate((LEFT, RIGHT)):
                dx, dy, a = mask(f, gid, mode)
                i = dx + 5
                t = px + 3 - dy
                row[j, t : t + a.shape[0], i : i + a.shape[1]] = a
            peak = int(abs(row[0] - row[1]).max())
            require(bool(peak) == (mode != NATIVE or px >= 16), "unexpected pair result")
            draw(x, y, str(peak) if peak else "全画素が一致", 25, 560, color=INK if peak else ACCENT)
    rule(1021)
    draw(
        54,
        1074,
        "上段は等倍の本文です。下段は「博」の同じ位置で測った濃度差の最大値です。濃度は 0 から 255 で表します。",
        22,
        480,
        color=MUTED,
    )
    Image.fromarray(matrix).save(out)


def size_label(n):
    return f"{n} px"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("compact", "screen", "out"):
        ap.add_argument(name, type=Path)
    proof(**vars(ap.parse_args()))

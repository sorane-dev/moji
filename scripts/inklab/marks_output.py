"""Proof the typesetter's actual gap, and make NFC / decomposed kana agree."""

import unicodedata as ud

import cv2
import numpy as np

from cubic import build_otf, snap_straights
from letter import raster
from marks_data import box, SIGNS
from marks import components


def words(text):
    """Return ordered unique pairs; accept precomposed or combining input."""
    normalized = ud.normalize("NFD", text.replace("゛", SIGNS[0]).replace("゜", SIGNS[1]))
    units = "".join(normalized.split())
    if not units or len(units) % 2:
        raise ValueError("濁点・半濁点のあるかなを指定してください。例　か゚ぼぽヴ")
    return list(
        dict.fromkeys("".join(components(units[i : i + 2])) for i in range(0, len(units), 2))
    )


def adjust(sheet, amount):
    """Let protruding tips give up space before narrowing a whole letter."""
    out = []
    for ops, p in sheet:
        x, y = p.T
        weight = np.clip((x - 71) / 37.0, 0, 1) * np.clip((68 - y) / 32.0, 0, 1)
        q = p + weight[:, None] * np.array(amount, dtype="float32")
        out.append((ops, snap_straights(ops, p, q)))
    return out


def move(rings, center, scale=1.0, delta=(0.0, 0.0)):
    return [
        (ops, (q - center) * scale + center + np.array(delta, dtype="float32")) for ops, q in rings
    ]


def finish(paths, minimum=1.4):
    """Secondary pass after snapping straight segments; no reference required."""
    if not paths:
        return []
    probe = raster([q for piece in paths for q in piece], 256).reshape(len(paths), 2, 256, 256)
    out = []
    for pair, (u, v) in zip(paths, probe, strict=True):
        d = cv2.distanceTransform((u < 128).astype("uint8"), cv2.DIST_L2, 5)
        gap = (d[v >= 128].min() * 0.5 - 0.5) if (v >= 128).any() else -1.0
        bounds = box(pair[1])
        if gap >= minimum and bounds[:2].min() >= -0.125 and bounds[2:].max() <= 128.125:
            out.append((pair, dict(adjusted=False, gap=float(gap))))
            continue
        base, mark = pair
        center = (bounds[:2] + bounds[2:]) * 0.5
        cb = np.array([64.0, 64.0])
        candidates = [
            (0.0, 0.0),
            (-3.0, 1.0),
            (-1.0, 3.0),
            (-4.0, 3.0),
            (-6.0, 1.0),
            (-6.0, 5.0),
            (-9.0, 4.0),
            (-11.0, 7.0),
        ]
        # Render centered stamps so protruding ink outside the original square
        # survives. Translate and cost them against each edited body.
        sizes = [1.0, 0.94, 0.87, 0.8, 0.72]
        bodies = [adjust(base, t) for t in candidates]
        stamps = [move(mark, center, s, cb - center) for s in sizes]
        masks = raster(bodies + stamps)
        best = np.inf
        saved = None
        radius = 22
        for i, (bx, by) in enumerate(candidates):
            gpen = 0.94 * (bx * bx + by * by)
            if gpen >= best:
                continue
            field = cv2.distanceTransform((masks[i] < 128).astype("uint8"), cv2.DIST_L2, 5)
            for j, size in enumerate(sizes):
                pen = gpen + ((1.0 - size) * 32) ** 2
                if pen >= best:
                    continue
                a = (masks[len(bodies) + j] >= 128).astype("uint8")
                x, y, w, h = cv2.boundingRect(a)
                if w * h == 0:
                    continue
                kernel = a[y : y + h, x : x + w]
                desired = center - cb + [x, y]
                lo, hi = (
                    np.rint(desired - radius).astype(int),
                    np.rint(desired + radius + 1).astype(int),
                )
                rows = np.arange(max(1, lo[1]), min(128 - h, hi[1]))
                cols = np.arange(max(1, lo[0]), min(128 - w, hi[0]))
                if not len(rows) * len(cols):
                    continue
                f = field[rows[0] : rows[-1] + h, cols[0] : cols[-1] + w]
                space = cv2.erode(f, kernel, anchor=(0, 0))[: len(rows), : len(cols)]
                dx = cols[None, :] - desired[0]
                dy = rows[:, None] - desired[1]
                energy = pen + dx**2 + dy**2 + 500 * np.maximum(0, minimum + 1.7 - space) ** 2
                b, c = np.unravel_index(energy.argmin(), energy.shape)
                if energy[b, c] < best:
                    best = energy[b, c]
                    correction = [float(dx[0, c]), float(dy[b, 0])]
                    saved = (
                        (bodies[i], move(mark, center, size, correction)),
                        dict(
                            adjusted=True,
                            gap=float(gap),
                            tip=[bx, by],
                            shift=correction,
                            scale=size,
                        ),
                    )
        if not saved:
            raise ValueError("字面の中に点を配置できません")
        out.append(saved)
    return out


def repair(cases, minimum=1.4):
    results = finish([r["paths"] for r in cases], minimum)
    return [dict(r, paths=p, proof=info) for r, (p, info) in zip(cases, results, strict=True)]


def compile_kana(voicer, cases, family, notice):
    glyphs = {}
    mapping = {}
    for i, c in enumerate(cases):
        seq = c["seq"]
        norm = ud.normalize("NFC", seq)
        base, sign = seq
        key = ord(norm) if len(norm) == 1 else 0x110000 + i
        glyphs[ord(base)] = voicer.source.read(base)
        glyphs[ord(sign)] = move(voicer.prepare(seq)["mark"], 0.0, delta=(-128.0, 0.0))
        glyphs[key] = c["paths"][0] + c["paths"][1]
        mapping[seq] = key
    blob = build_otf(glyphs, family, notice, sequences=mapping, zero_width=set(map(ord, SIGNS)))
    return blob, mapping


def shape_test(blob, items):
    """Check that GSUB creates one advance, with the same glyph for NFC/NFD."""
    import uharfbuzz as hb

    font = hb.Font(hb.Face(blob))
    table = {}
    for pair in items:
        for direction in ["ltr", "ttb"]:
            expected = None
            for s in dict.fromkeys((pair, ud.normalize("NFC", pair))):
                buf = hb.Buffer()
                buf.add_str(s)
                buf.guess_segment_properties()
                buf.direction = direction
                hb.shape(font, buf)
                codes = [i.codepoint for i in buf.glyph_infos]
                pos = buf.glyph_positions
                if len(codes) != 1 or not codes[0] or (expected and expected != codes):
                    raise ValueError(f"{pair} の結合を確認できません。{direction} {codes}")
                expected = codes
                width = pos[0].x_advance if direction == "ltr" else -pos[0].y_advance
                if width != 1000:
                    raise ValueError(f"{pair} の送り幅が 1 em ではありません")
                if pair in table and table[pair] != codes[0]:
                    raise ValueError(f"{pair} の縦横が一致しません")
                table[pair] = codes[0]
    if len(set(table.values())) != len(table):
        raise ValueError("異なる組み合わせが同じグリフを参照しています")
    return table

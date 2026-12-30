"""Obtain cursive glyphs from the original OFL sources, not from PUA arithmetic."""

from __future__ import annotations

import hashlib
import json
import shutil
from io import BytesIO
from pathlib import Path
from statistics import median

import freetype as ft
import numpy as np
import uharfbuzz as hb
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from bunsen_gothic.gothic_quality import render, soft_iou
from bunsen_gothic.static_proof import outline
from noto_parts import check, sha, shape

from .marks import compose
from .repertoire import equivalent, mapping
from .static import EM, ORIGIN, SCALE, credit, replace

HENTAIGANA = range(0x1B001, 0x1B11F)
# Fit the adjacent hiragana's size, weight and space for the voicing marks.
# Both output fonts are static Regular (400).
OPTICAL = {"Sans": (400, 0.94), "Serif": (400, 0.92)}
KANA = {
    "Serif": "NotoSerifHentaigana[wght].ttf",
    "Sans": "NotoSansHentaigana-Regular.ttf",
}
ARCHAIC_YE = 0x1B001
YE_NAME = "archaicYehiragana"
ADMIN = "acgjm.ttf"
GOTHIC = "BunsenGothic-GJ-Regular.woff2"
DIGESTS = {
    KANA["Sans"]: "10a4d9142124fcf5969a370460ab9bd8b99fc216e1925b474072090cbaaa735c",
    KANA["Serif"]: "94d31f3669977a8464d7f4c6597a2c0bacab636e70548e1a3184ffc7e0a5abf1",
    "OFL.txt": "4061fdf96d90c8337d66506bbc240e0e1b5a58132967842ab831f6c76e821a28",
    ADMIN: "8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85",
    GOTHIC: "9049630134d3dae6949d44ee909f34bc1c689d2729fc29a9c47242da886c163a",
    "GJ/NOTICE.txt": "4882bfdd74036ad8bc01d00d5a346b1891db638fd93033c3a31e4c215282c30e",
    "GJ/OFL.txt": "5a3f9917a176e1e6e7381f2a8c9438390110a97871cf357c9dde81ac3864bd19",
}


def verify_inputs(directory):
    for file, expected in DIGESTS.items():
        check(sha(directory / file) == expected, f"Wrong supplemental input {file}")


def notices(directory, out):
    folder = out / "UPSTREAM"
    for source, destination in (
        ("OFL.txt", "NotoHentaigana"),
        ("GJ/NOTICE.txt", "BunsenGothicGJ"),
        ("GJ/OFL.txt", "BunsenGothicGJ"),
    ):
        path = folder / destination
        path.mkdir(exist_ok=True)
        shutil.copyfile(directory / source, path / source.split("/")[-1])
    # Same notices in the published independent GJ member and KAGE Gothic.
    shutil.copytree(
        folder / "BunsenKAGEGothic" / "LICENSES", folder / "BunsenGothicGJ" / "LICENSES"
    )
    with (out / "NOTICE.txt").open("a", encoding="utf8") as fp:
        fp.write("\nNoto Serif Hentaigana 1.000 and Noto Sans Hentaigana Regular.\n")
        fp.write(
            "The Sans master was compiled locally from the upstream Glyphs project,\n"
        )
        fp.write("commit 3aa4d30ee04254d3d0a69c500de7fda494e3b302. Scaled outlines,\n")
        fp.write(
            "repositioned combining marks and assigned archaicYehiragana to U+1B001.\n"
        )
        fp.write(
            (directory / "OFL.txt").read_text(encoding="utf8").splitlines()[0] + "\n"
        )
        fp.write(
            "GJ drawings adapted from the standalone Bunsen Gothic GJ face 0.25.0-preview.2\n"
        )
        fp.write("and Add Character_GJMincho 20260818. See UPSTREAM/BunsenGothicGJ/\n")
        fp.write("and UPSTREAM/BunsenKAGEMincho/LICENSES/ACGJM-OFL.txt.\n")


def kana_glyph(glyphs, name, scale):
    """Scale quadratic contours around the Japanese em center. Discard VF instructions."""
    outline = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(outline)
    pen = TTGlyphPen(None)
    shift = 1 - scale
    a = SCALE * scale
    outline.replay(
        TransformPen(pen, (a, 0, 0, a, EM / 2 * shift, (ORIGIN - EM / 2) * shift))
    )
    return pen.glyph(dropImpliedOnCurves=True)


def kana_map(source, style):
    cmap = source.getBestCmap().copy()
    if style == "Sans":
        # The upstream Glyphs file archaicY_e-hiragana references _sketch/u1B001.png,
        # but the Regular master does not put that drawing into the compiled cmap.
        check(
            ARCHAIC_YE not in cmap and YE_NAME in source.getGlyphOrder(),
            "Unexpected archaic ye",
        )
        cmap[ARCHAIC_YE] = YE_NAME
    check(len({cmap[c] for c in HENTAIGANA}) == len(HENTAIGANA), "Unavailable kana")
    return cmap


def hentaigana(base, target, changes, directory):
    weight, scale = OPTICAL[base.style]
    path = directory / KANA[base.style]
    with TTFont(path) as source:
        check(source["head"].unitsPerEm == 1000, "Expected 1000 em hentaigana")
        if base.style == "Serif":
            instantiateVariableFont(source, {"wght": weight}, inplace=True)
        check(source["OS/2"].usWeightClass == weight, "Expected Regular kana")
        cmap = kana_map(source, base.style)
        glyphs = source.getGlyphSet()
        for c in HENTAIGANA:
            dest = target[c,]
            check(
                dest not in changes and source["hmtx"][cmap[c]][0] == 1000,
                "Ambiguous kana",
            )
            replace(base.mj, dest, kana_glyph(glyphs, cmap[c], scale))
            changes[dest] = (
                "hentaigana",
                f"Noto{base.style}Hentaigana {cmap[c]} wght={weight} scale={scale}",
            )
        credit(base.mj, source["name"].getDebugName(0))
        return compose(base, target, changes, path, source, scale, weight, HENTAIGANA)


def identities(admin):
    """The name, not code point order or GID, identifies an administrative character."""
    result = {}
    for c, n in admin.getBestCmap().items():
        if c in (32, 160):
            continue
        check(
            n.startswith("gj") and len(n) == 8 and n[2:].isdigit(),
            f"Unexpected GJ name {n}",
        )
        result[c] = n.upper()
    check(
        len(result) == 9420
        and set(result.values()) == {f"GJ{i:06d}" for i in range(1, 9421)},
        "Incomplete administrative repertoire",
    )
    return result


CURSIVE_SHA = "f86c597cfab3cd9a0710f6cce83409e55cafb8f20d38fea8f911339bd1a91562"


def approved_cursive():
    path = Path(__file__).with_name("gj-cursive.json")
    check(sha(path) == CURSIVE_SHA, "Unexpected GJ drawings")
    data = json.loads(path.read_text(encoding="utf8"))
    check(
        len(data) == 9
        and all(isinstance(r, str) for rings in data.values() for r in rings),
        "Expected complete quadratic drawings",
    )
    return data


def administrative(base, target, directory):
    # The MJ member of Bunsen Gothic has a different license and is never opened.
    source = directory / (GOTHIC if base.style == "Sans" else ADMIN)
    result = {}
    approved = approved_cursive() if base.style == "Sans" else {}
    with TTFont(source) as src, TTFont(directory / ADMIN, lazy=True) as admin:
        ids = identities(admin)
        equivalent(target, mapping(src))
        names = src.getBestCmap()
        factor = EM / src["head"].unitsPerEm
        check(factor == (1 if base.style == "Sans" else 2), "GJ em changed")
        for c, label in ids.items():
            n = names[c]
            g = src["glyf"][n]
            check(
                not g.isComposite() and src["hmtx"][n][0] * factor == EM, "Bad GJ donor"
            )
            g.removeHinting()
            if factor != 1:
                g.coordinates.scale((factor, factor))
            method = "gj-proof" if base.style == "Sans" else "gj-original"
            if label in approved:
                g = outline(admin["glyf"][label.lower()], approved.pop(label))
                method = "gj-cursive"
            dest = target[c,]
            replace(base.gj, dest, g)
            result[dest] = (method, label)
    check(not approved, "Unmapped GJ redraw")
    return result


def raster(face, cp, size):
    gid = face.get_char_index(cp)
    check(gid > 0, f"Unmapped U+{cp:04X}")
    return render(face, gid, size, pad=size // 4, baseline=round(size * 0.88))


def kana_reference(directory, style, size):
    weight, scale = OPTICAL[style]
    source = ft.Face(str(directory / KANA[style]))
    if style == "Serif":
        source.set_var_design_coords([weight])
    # FreeType transforms the original variable outlines at raster time.
    a = round(scale * 65536)
    shift = (1 - scale) * size * 64
    source.set_transform(
        ft.Matrix(a, 0, 0, a),
        ft.Vector(round(shift / 2), round((ORIGIN / EM - 0.5) * shift)),
    )
    return source


def gj_reference(directory, style):
    if style == "Serif":
        return ft.Face(str(directory / ADMIN))
    # WOFF2 support is optional in FreeType.
    with TTFont(directory / GOTHIC) as source:
        # Compare the nine new drawings against the approved vector file at
        # their saved code points. The independent test against acgjm follows.
        with TTFont(directory / ADMIN, lazy=True) as admin:
            ids = {name: c for c, name in identities(admin).items()}
            for label, rings in approved_cursive().items():
                n = source.getBestCmap()[ids[label]]
                replace(source, n, outline(admin["glyf"][label.lower()], rings))
        stream = BytesIO()
        source.flavor = None
        source.save(stream)
        return ft.Face.from_bytes(stream.getvalue())


def fidelity(face, reference, cps, size, threshold):
    seen = {}
    ious = []
    black = []
    for cp in cps:
        a = raster(face, cp, size)
        if cp == ARCHAIC_YE and not reference.get_char_index(cp):
            gid = reference.get_name_index(YE_NAME.encode("ascii"))
            check(gid > 0, "Missing named archaic ye")
            b = render(reference, gid, size, pad=size // 4, baseline=round(size * 0.88))
        else:
            b = raster(reference, cp, size)
        check(a.any() and b.any(), f"Empty U+{cp:04X}")
        other = seen.setdefault(hashlib.sha256(a).digest(), cp)
        check(other == cp, f"Duplicate U+{cp:04X} and U+{other:04X}")
        black.append(float(a.sum()) / 255 / size**2)
        score = soft_iou(a, b)
        check(score >= threshold, f"Unexpected U+{cp:04X} source IoU {score}")
        ious.append(score)
    return {
        "drawings": len(seen),
        "px": size,
        "blank": 0,
        "duplicates": 0,
        "min_iou": round(min(ious), 6),
        "median_iou": round(median(ious), 6),
        "median_ink": round(median(black), 6),
    }


def pup_faces(path, faces):
    data = path.read_bytes()
    shapers = [hb.Font(hb.Face(data, i)) for i in range(2)]
    for direction in ("ltr", "ttb"):
        for cp in range(0x10022A, 0x1002F4):
            masks = []
            for font, face in zip(shapers, faces, strict=True):
                seq = shape(font, range(font.face.glyph_count), [cp], direction)
                check(len(seq) == 1 and seq[0][0] > 0, "Missing shared PUP")
                gid, *metrics = seq[0]
                masks.append((metrics, render(face, gid, 144, pad=36, baseline=127)))
            (a, x), (b, y) = masks
            check(
                a == b and x.any() and np.array_equal(x, y),
                f"PUP face mismatch U+{cp:06X} {direction}",
            )
    return 202


def audit(path, directory, style):
    mj, gj = [ft.Face(str(path), index=i) for i in range(2)]
    with TTFont(directory / ADMIN, lazy=True) as admin:
        ids = identities(admin)
    kana = fidelity(mj, kana_reference(directory, style, 256), HENTAIGANA, 256, 0.995)
    kana["weight"], kana["scale"] = OPTICAL[style]
    hira = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわゐゑをん"
    kana["hiragana_median_ink"] = round(
        median(float(raster(mj, ord(c), 256).sum()) / 255 / 256**2 for c in hira), 6
    )
    return {
        "hentaigana": kana,
        "GJ": fidelity(gj, gj_reference(directory, style), ids, 144, 0.998),
        "PUP_both_faces": pup_faces(path, [mj, gj]) if style == "Sans" else 0,
    }

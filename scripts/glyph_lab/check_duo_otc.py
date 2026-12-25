"""Read back the published Duo collection at both face indices. No font installation."""

import argparse
import ctypes
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import freetype as ft
import uharfbuzz as hb
from duo_otc import FACES, HASHES, digest, name, require, verify
from fontTools.ttLib import TTFont
from pan_plan import reach, store

EXPECTED = {
    "MJ": (61360, 66063, "Bunsen Mincho Duo MJ", "IPA Font License"),
    "GJ": (9422, 9422, "Bunsen Mincho GJ", "SIL Open Font License"),
}


def render(face, gid, px):
    face.set_pixel_sizes(0, px)
    face.load_glyph(gid, ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_BITMAP)
    glyph = face.glyph
    bitmap = glyph.bitmap
    data = ctypes.string_at(bitmap._FT_Bitmap.buffer, abs(bitmap.pitch) * bitmap.rows)
    return (glyph.advance.x, glyph.bitmap_left, glyph.bitmap_top, bitmap.width, bitmap.rows, data)


def layout(font, codes, vertical):
    buf = hb.Buffer()
    buf.add_codepoints(list(codes))
    buf.guess_segment_properties()
    buf.direction = "ttb" if vertical else "ltr"
    buf.language = "ja"
    hb.shape(font, buf, {"vert": vertical})
    return [
        (i.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset)
        for i, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def inspect(source, path, variant, group, index, ots, pixels):
    ref = source / group / name(group, variant)
    total, nkeys, family, license_label = EXPECTED[group]
    require(digest(ref) == HASHES[variant][group], "wrong reference OTF")
    with TTFont(ref, lazy=True) as before, TTFont(path, fontNumber=index, lazy=True) as current:
        mapping = reach(current)
        require(len(mapping) == nkeys and mapping == reach(before), "incorrect mapping")
        require(
            len(current.getGlyphOrder()) == total and current["name"].getDebugName(1) == family,
            "wrong font identity",
        )
        require(license_label in current["name"].getDebugName(13), "incorrect license")
        require(set(before.reader.keys()) == set(current.reader.keys()), "changed table set")
        for tag in before.reader.keys():
            require(before.reader[tag] == current.reader[tag], f"changed table {tag}")
        if variant == "variable":
            (axis,) = current["fvar"].axes
            require(
                (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue) == ("wght", 300, 400, 700),
                "incorrect axis",
            )
            weights = [int(instance.coordinates["wght"]) for instance in current["fvar"].instances]
            require(weights == [300, 400, 500, 600, 700], "wrong instance list")
        else:
            weights = [400]
            require("fvar" not in current, "unexpected variation axis")
    with TemporaryDirectory() as tmp:
        subprocess.run([ots, path, Path(tmp) / "sanitized.otf", str(index)], check=True)
    ft_ref, ft_otc = ft.Face(str(ref)), ft.Face(str(path), index=index)
    require(
        ft_otc.num_faces == 2 and ft_otc.num_glyphs == total and ft_otc.family_name.decode() == family,
        "unexpected FreeType face",
    )
    on_disk = hb.Font(hb.Face(hb.Blob.from_file_path(str(ref)), 0))
    member = hb.Font(hb.Face(hb.Blob.from_file_path(str(path)), index))
    require(member.face.glyph_count == total and member.face.upem == 16384, "wrong face in shaper")
    for w in weights:
        if variant == "variable":
            for f in (ft_ref, ft_otc):
                f.set_var_design_coords([w])
            for f in (on_disk, member):
                f.set_variations({"wght": w})
        for codes in mapping:
            for direction in (False, True):
                left = layout(on_disk, codes, direction)
                require(
                    left and left == layout(member, codes, direction),
                    f"layout mismatch {group} {codes} {w}",
                )
        for size in pixels:
            for gid in range(total):
                require(
                    render(ft_ref, gid, size) == render(ft_otc, gid, size),
                    f"rendering mismatch {group} {gid} {w} {size}px",
                )
        print("verified", group, variant, w, len(mapping), total, flush=True)
    return dict(
        index=index,
        family=family,
        source_otf=ref.name,
        license_label=license_label,
        ots="passed",
        glyph_count=total,
        keys=len(mapping),
        weights=weights,
        sequences=dict(
            Counter("scalar" if len(k) == 1 else "IVS" if k[1] >= 0xE0100 else "SVS" for k in mapping)
        ),
        shaping_cases=len(mapping) * len(weights) * 2,
        rendering_cases=total * len(weights) * len(pixels),
    )


def check(source, collections, variant, ots, output):
    path = collections / name("collection", variant)
    info = verify(path, variant)
    sizes = (24, 128)
    info.update(file=path.name, shaper=hb.version_string(), freetype=ft.version(), pixels=sizes)
    for index, group in enumerate(FACES):
        info["faces"][group].update(inspect(source, path, variant, group, index, ots, sizes))
    store(output, info)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path, help="unpacked v0.10.0 Duo OTF package")
    p.add_argument("collections", type=Path)
    p.add_argument("variant", choices=HASHES)
    p.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    p.add_argument("--output", type=Path, required=True)
    check(**vars(p.parse_args()))

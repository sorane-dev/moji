"""Small proof fonts, preserving original TrueType off-curve flags and seams."""

from io import BytesIO
from pathlib import Path
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.pointPen import PointToSegmentPen

EM = 1000
TIMESTAMP = 3849984000


def ttf_glyph(points, on, ends, *, long_line=False):
    point = np.rint(points).astype("int32")
    if len(point) != len(on) or len(point) != len(ends) or not len(point) or not ends[-1]:
        raise ValueError("Incomplete TrueType outline")
    limit = 32000 if long_line else 16000
    if (
        not np.isfinite(points).all()
        or np.max(np.abs(points)) > limit
        or (long_line and np.ptp(point, axis=0).max() > 32767)
    ):
        raise ValueError("Point outside the supported coordinate range")
    glyph = Glyph()
    glyph.endPtsOfContours = np.flatnonzero(ends).tolist()
    glyph.numberOfContours = len(glyph.endPtsOfContours)
    glyph.coordinates = GlyphCoordinates(map(tuple, point.tolist()))
    glyph.flags = bytearray(np.asarray(on, np.uint8))
    glyph.program = Program()
    glyph.program.fromBytecode([])
    return glyph


def split_nodes(p, on, ends, offset, codes):
    return {
        int(code): (p[a:b], on[a:b], ends[a:b]) for code, a, b in zip(codes, offset, offset[1:])
    }


def svg_path(p, on, ends, baseline=880):
    pen = SVGPathPen(None, ntos=lambda v: format(v, ".2f").rstrip("0").rstrip("."))
    draw = PointToSegmentPen(pen, outputImpliedClosingLine=True)
    start = True
    for (x, y), curve, end in zip(p, on, ends, strict=True):
        if start:
            draw.beginPath()
        draw.addPoint((float(x), float(baseline - y)), segmentType="qcurve" if curve else None)
        if end:
            draw.endPath()
        start = bool(end)
    if not start:
        raise ValueError("unclosed contour")
    return pen.getCommands()


def svg_xml(d, em=1000):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {em} {em}"><path fill="#161b1c" fill-rule="nonzero" d="{d}"/></svg>\n'


def name_for(cp):
    return f"uni{cp:04X}" if cp <= 65535 else f"u{cp:X}"


def proof_font(
    shapes, family="Ink Lab Proof", shift=None, weight=400, asc=880, notice=None, axis=None
):
    """Map scalar -> (P, on, contourEnds); shift holds deltas at 200/700/900."""
    variable = shift is not None
    b = FontBuilder(EM, isTTF=True)
    b.font.recalcTimestamp = False
    b.font["head"].created = b.font["head"].modified = TIMESTAMP
    codes = sorted(shapes)
    names = {cp: name_for(cp) for cp in codes}
    order = [".notdef", "space", *names.values()]
    if 32 in names:
        raise ValueError("space is already present")
    b.setupGlyphOrder(order)
    b.setupCharacterMap({32: "space", **names})
    glyphs = {".notdef": Glyph(), "space": Glyph()}
    horiz = {".notdef": (EM, 0), "space": (500, 0)}
    vert = {".notdef": (EM, 0), "space": (EM, 0)}
    variations = {".notdef": [], "space": []}
    for u in codes:
        name = names[u]
        pos, on, ends = shapes[u]
        g = ttf_glyph(pos, on, ends)
        glyphs[name] = g
        horiz[name] = (EM, round(float(pos[:, 0].min())))
        vert[name] = (EM, asc - round(float(pos[:, 1].max())))
        if variable:
            # Four phantom points keep the pen origin and advances fixed.
            changes = np.rint(pos[:, None] + shift[u]).astype("int32") - np.rint(
                pos[:, None]
            ).astype("int32")
            variations[name] = [
                TupleVariation({"wght": support}, list(map(tuple, delta.tolist())) + [(0, 0)] * 4)
                for support, delta in zip(
                    [(-1.0, -1.0, 0.0), (0.0, 0.6, 1.0), (0.6, 1.0, 1.0)],
                    changes.transpose(1, 0, 2),
                    strict=True,
                )
            ]
    b.setupGlyf(glyphs)
    b.setupHorizontalMetrics(horiz)
    b.setupHorizontalHeader(ascent=asc, descent=asc - EM, lineGap=0)
    b.setupVerticalMetrics(vert)
    b.setupVerticalHeader(ascent=EM // 2, descent=-EM // 2, lineGap=0)
    style = "Regular"
    ps = family.replace(" ", "").replace("-", "") + "-" + style
    namespec = dict(
        familyName=family,
        styleName=style,
        uniqueFontIdentifier=ps + "-0.101",
        fullName=family + " " + style,
        psName=ps,
        version="Version 0.101",
        description="Experimental machine-generated type specimen. Check individual glyphs before use.",
    )
    if notice:
        namespec.update(
            copyright=notice,
            licenseDescription="This Font Software is licensed under the SIL Open Font License, Version 1.1.",
            licenseInfoURL="https://openfontlicense.org/",
        )
    b.setupNameTable(namespec)
    b.setupOS2(
        sTypoAscender=asc,
        sTypoDescender=asc - EM,
        sTypoLineGap=0,
        usWinAscent=max(asc, b.font["head"].yMax, 1160),
        usWinDescent=max(EM - asc, -b.font["head"].yMin, 330),
        fsType=0,
        usWeightClass=int(weight),
        achVendID="NONE",
    )
    b.setupPost()
    b.setupMaxp()
    if variable:
        styles = [(200, "ExtraLight"), (400, "Regular"), (700, "Bold"), (900, "Black")]
        b.setupFvar(
            [("wght", 200, 400, 900, "Weight")],
            [dict(location={"wght": w}, stylename=st) for w, st in styles],
        )
        b.setupGvar(variations)
        if axis is not None:
            from weight_axis import attach

            attach(b.font, axis)
        b.setupStat(
            [
                dict(
                    tag="wght",
                    name="Weight",
                    values=[
                        dict(value=w, name=label, flags=2 if w == 400 else 0) for w, label in styles
                    ],
                )
            ]
        )
    out = BytesIO()
    b.save(out)
    return out.getvalue()


def credits(files, folder):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    copyright = []
    for file in files:
        path = Path(file)
        with TTFont(path, lazy=True, fontNumber=0) as font:
            line = font["name"].getDebugName(0) or ""
        if line and line not in copyright:
            copyright.append(line)
        license_path = path.parent / "OFL.txt"
        if not license_path.is_file():
            license_path = path.parent / (path.stem.split("CJK")[0] + "-LICENSE")
        body = license_path.read_text(encoding="utf-8-sig")
        if "OPEN FONT LICENSE" not in body.upper():
            raise ValueError(f"OFL not found for {path}")
        key = path.stem.split("[")[0]
        (folder / (key + "-OFL.txt")).write_text(line + "\n\n" + body, encoding="utf8")
    return "\n".join(copyright)

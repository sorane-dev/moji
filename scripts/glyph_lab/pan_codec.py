"""Integral Type-2 charstrings for image-derived outlines with three masters.

All coordinates use the same grid and winding for CFF1 Regular and CFF2.
Compact runs of lines/cubics, keeping every blend under the operand limit.
"""

from io import BytesIO

from fontTools.cffLib import FDArrayIndex, FDSelect, FontDict
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString

UPEM = 16384
ASCENT = round(0.88 * UPEM)


def encode(n):
    if -107 <= n <= 107:
        return bytes([139 + n])
    if 108 <= n <= 1131:
        v = n - 108
        return bytes([247 + (v >> 8), v & 255])
    if -1131 <= n <= -108:
        v = -108 - n
        return bytes([251 + (v >> 8), v & 255])
    return b"\x1c" + int(n).to_bytes(2, "big", signed=True)


NUM = {k: encode(k) for k in range(-18000, 18001)}


def program(loops, advance=UPEM, moves=None):
    # 'moves' is one 3 x 2 array per on-curve point, in CFF region order.
    vf = moves is not None
    out = []
    if not vf and advance != UPEM:
        out.append(encode(advance))
    prev = (0, 0)
    prev_delta = (0, 0, 0, 0, 0, 0)
    ix = 0
    for tags, xy in loops:
        if not tags or tags[0] != 1 or len(tags) != len(xy):
            raise ValueError("malformed contour")
        owners = []
        keys = []
        j = 0
        while j < len(tags):
            if tags[j] != 1:
                raise ValueError("missing on-curve point")
            keys.append(j)
            j += 1 if j + 1 == len(tags) or tags[j + 1] == 1 else 3
        if j != len(tags):
            raise ValueError("bad cubic")
        if vf:
            for q in moves[ix : ix + len(keys)]:
                owners.append((q[0][0], q[1][0], q[2][0], q[0][1], q[1][1], q[2][1]))
            if len(owners) != len(keys):
                raise ValueError("missing motion")
            ix += len(keys)
        vals = []
        op = None
        count = 0

        def flush():
            if not vals:
                return
            variable = any(x[1] is not None for x in vals)
            if variable:
                # Emit constant groups around blend operations. Most controls
                # move rigidly with their nearest endpoints.
                i = 0
                while i < len(vals):
                    if vals[i][1] is None:
                        out.extend(vals[i][0])
                        i += 1
                        continue
                    begin = i
                    while i < len(vals) and vals[i][1] is not None:
                        out.extend(vals[i][0])
                        i += 1
                    for k in range(begin, i):
                        out.extend(vals[k][1])
                    out.extend((NUM[2 * (i - begin)], b"\x10"))
            else:
                for pair, _ in vals:
                    out.extend(pair)
            out.append(op)
            vals.clear()

        # First the move, then the actual line/cubic sequence. Straight closing
        # edges are implicit. A final cubic returns to the initial point.
        limit = len(keys) + int(tags[-1] != 1)
        for index in range(limit):
            k = index % len(keys)
            end = keys[k]
            if index == 0:
                command = b"\x15"
                points = ((end, k),)
            elif end - keys[k - 1] == 1:
                command = b"\x05"
                points = ((end, k),)
            else:
                command = b"\x08"
                points = ((end - 2, k - 1), (end - 1, k), (end, k))
            if op != command or len(vals) + len(points) > 20:
                flush()
            op = command
            for pt, owner in points:
                x, y = xy[pt]
                dx, dy = x - prev[0], y - prev[1]
                pair = (NUM.get(dx) or encode(dx), NUM.get(dy) or encode(dy))
                prev = (x, y)
                change = None
                if vf:
                    shift = owners[owner]
                    if shift != prev_delta:
                        change = [
                            NUM.get(a - b) or encode(a - b) for a, b in zip(shift, prev_delta, strict=True)
                        ]
                    prev_delta = shift
                vals.append((pair, change))
                count += 1
        flush()
        if count < len(tags):
            raise ValueError("dropped coordinates")
    if vf and ix != len(moves):
        raise ValueError("unexpected displacements")
    if not vf:
        out.append(b"\x0e")
    return b"".join(out)


def cid(fb, ps, family, chars, box, *, version="0.902", postscript=None):
    # CID keys avoid the CFF1 custom-string limit for the full 65,471-glyph MJ face.
    face_name = postscript or (ps + "-Regular")
    info = dict(
        ROS=("Adobe", "Identity", 0),
        CIDCount=len(chars),
        FontBBox=list(box),
        FontName=face_name,
        FamilyName=family,
        FullName=family + " Regular",
        version=version,
    )
    fb.setupCFF(face_name, info, chars, dict(defaultWidthX=UPEM, nominalWidthX=0))
    cff = fb.font["CFF "].cff
    top = cff.topDictIndex[0]
    array = FDArrayIndex()
    array.strings = None
    array.GlobalSubrs = cff.GlobalSubrs
    fd = FontDict()
    fd.FontName = face_name + "-FD"
    fd.Private = top.Private
    del top.Private
    array.append(fd)
    select = FDSelect(format=3)
    select.gidArray = [0] * len(chars)
    top.FDSelect = select
    top.FDArray = array
    top.CharStrings.fdSelect = select
    top.CharStrings.fdArray = array
    for c in chars.values():
        c.fdSelectIndex = 0


def mini(rows):
    """Small regular font for measuring the input contour before inference."""
    import freetype as ft

    names = [".notdef"] + [f"g{i}" for i in range(len(rows))]
    fb = FontBuilder(UPEM, isTTF=False)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({0xF0000 + i: v for i, v in enumerate(names[1:])})
    fb.setupHorizontalMetrics({v: (UPEM, 0) for v in names})
    fb.setupHorizontalHeader(ascent=ASCENT, descent=ASCENT - UPEM)
    fb.setupNameTable(dict(familyName="Local trace", styleName="Regular"))
    fb.setupOS2()
    fb.setupPost(keepGlyphNames=False)
    chars = {".notdef": T2CharString(bytecode=b"\x0e")}
    for name, loops in zip(names[1:], rows, strict=True):
        chars[name] = T2CharString(bytecode=program(loops))
    fb.setupCFF("LocalTrace", {}, chars, {"defaultWidthX": UPEM})
    fb.setupMaxp()
    fb.font.recalcBBoxes = False
    data = BytesIO()
    fb.save(data)
    data.seek(0)
    face = ft.Face(data)
    return face, [face.get_char_index(0xF0000 + i) for i in range(len(rows))]

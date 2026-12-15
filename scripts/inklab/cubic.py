"""Match real CFF contours to role masks and write intact cubic outlines.

Coordinates in memory are pixels in the 128-unit design square, y downward.
This module has no access to the query target during composition.
"""

from io import BytesIO

import cv2
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont

from fontout import name_for, TIMESTAMP
from pieces_seam import bounds


def unpack_commands(record):
    pts = []
    actions = []
    for op, args in record:
        if op == "moveTo":
            assert not actions
        if op not in ("moveTo", "lineTo", "curveTo", "closePath"):
            raise ValueError("CFF outlines expected")
        pts.extend(args)
        actions.append(op)
        if op == "closePath":
            q = np.array(pts, "float32")
            q[:, 1] = 880 - q[:, 1]
            yield (tuple(actions), q * 0.128)
            pts = []
            actions = []
    if actions:
        raise ValueError("open subpath")


def draw(paths, pen, up=True, rounded=False, fraction_bits=0):
    for ops, p in paths:
        coords = p.astype("float64") * (1000.0 / 128.0)
        if up:
            coords[:, 1] = 880 - coords[:, 1]
        if rounded and fraction_bits:
            unit = 1 << fraction_bits
            coords = np.rint(coords * unit) / unit
        elif rounded:
            coords = coords.round().astype("int32")
        xy = list(map(tuple, coords.tolist()))
        i = 0
        for op in ops:
            if op == "closePath":
                pen.closePath()
                continue
            n = 3 if op == "curveTo" else 1
            getattr(pen, op)(*xy[i : i + n])
            i += n
        assert i == len(p)


def svg(paths):
    pen = SVGPathPen(None)
    draw(paths, pen, False, True)
    return pen.getCommands()


def sample_path(ops, p):
    # Densely sample the *boundary* to assign a whole loop, including counters,
    # to one side. No resampling of controls in the written font.
    segments = [p[0]]
    i = 1
    t = np.arange(1, 9, dtype="float32")[:, None] / 8
    for op in ops[1:]:
        if op == "lineTo":
            segments.append(p[i])
            i += 1
        elif op == "curveTo":
            a, b, c, d = p[i - 1 : i + 3]
            curve = a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * c * t * t * (1 - t) + d * t**3
            segments.extend(curve)
            i += 3
    start = np.stack(segments)
    delta = np.roll(start, -1, 0) - start
    length = np.maximum(0.001, np.linalg.norm(delta, axis=1))
    distance = np.cumsum(length)
    pos = np.linspace(0, distance[-1], max(9, int(distance[-1] * 1.5)), endpoint=False)
    k = np.searchsorted(distance, pos)
    return start[k] + delta[k] * (1 - (distance[k] - pos) / length[k])[:, None]


def samples(paths):
    return [sample_path(*ring) for ring in paths]


def separate(paths, parts, turned):
    a, b = parts
    if turned:
        a, b = a.T, b.T
    da = cv2.distanceTransform((a < 55).astype("uint8"), cv2.DIST_L2, 5)
    db = cv2.distanceTransform((b < 55).astype("uint8"), cv2.DIST_L2, 5)
    sets = [[], []]
    errors = [0.0, 0.0]
    count = [0, 0]
    for path, p in zip(paths, samples(paths), strict=True):
        x, y = p.astype("int32").clip(0, 127).T
        agree = (da[y, x] - db[y, x]).clip(-2.0, 2.0) * 0.25 + 0.5
        side = int(agree.sum() >= len(agree) * 0.5)
        sets[side].append(path)
        errors[side] += np.abs(agree - side).sum()
        count[side] += len(agree)
    return [(paths, float(e / max(1, c))) for paths, e, c in zip(sets, errors, count)]


def map_box(paths, box, from_box):
    src = from_box[:2]
    scale = np.maximum(3.0, box[2:] - box[:2]) / np.maximum(1.0, from_box[2:] - src)
    return [(ops, (v - src) * scale + box[:2]) for ops, v in paths]


def turn_box(rect, turn):
    return rect[[1, 0, 3, 2]] if turn else rect


def distance2d(a, b):
    return np.sum((a - b) ** 2, -1)


def sample_flow(grid, xy):
    # Field samples are defined at patch centers.
    n = grid.shape[0]
    coords = (xy * n / 128 - 0.5).clip(0, n - 1.00001)
    x, y = coords.astype(int).T
    wx, wy = (coords - np.stack([x, y], -1)).T
    low = grid[y, x] * (1 - wx[:, None]) + grid[y, x + 1] * wx[:, None]
    high = grid[y + 1, x] * (1 - wx[:, None]) + grid[y + 1, x + 1] * wx[:, None]
    return low * (1 - wy[:, None]) + high * wy[:, None]


def snap_straights(ops, p, q):
    # All segments that began horizontal or vertical share endpoint coordinates.
    i = 0
    pairs = []
    for op in ops[1:]:
        if op == "curveTo":
            i += 3
            continue
        j = i + 1 if op == "lineTo" else 0
        for k in range(2):
            if abs(p[i, k] - p[j, k]) < 0.01:
                pairs.append((k, i, j))
        i = j
    for k in (0, 1):
        groups = np.arange(len(p))
        for axis, a, b in pairs:
            if axis == k:
                groups[groups == groups[b]] = groups[a]
        sums = np.bincount(groups, weights=q[:, k])
        counts = np.bincount(groups)
        q[:, k] = sums[groups] / counts[groups]
    return q


def displace(paths, field, width=1.4, strength=1.0):
    # Convert the backward sampling flow into a forward change in the point positions.
    field = cv2.GaussianBlur(field, (0, 0), width) if width else field
    out = []
    for ops, p in paths:
        q = p.copy()
        for _ in range(3):
            q = p - strength * sample_flow(field, q)
        out.append((ops, snap_straights(ops, p, q)))
    return out


class Contours:
    def __init__(self, path):
        self.font = TTFont(path, fontNumber=0)
        self.glyphs = self.font.getGlyphSet()
        self.cmap = self.font.getBestCmap()
        assert self.font["head"].unitsPerEm == 1000
        self.cache = {}

    def close(self):
        self.font.close()

    def read(self, c):
        if c not in self.cache:
            rec = DecomposingRecordingPen(self.glyphs)
            self.glyphs[self.cmap[ord(c)]].draw(rec)
            self.cache[c] = list(unpack_commands(rec.value))
        return self.cache[c]

    def role(self, cases, q, side, proposals, box):
        turn = q[0] == "⿱"
        target = turn_box(box, turn)
        selected = None
        for i in proposals:
            donor, desc, _ = cases.train[i]
            assert desc[0] == q[0] and desc[side + 1] == q[side + 1]
            path = self.read(donor)
            group, err = separate(path, cases.parts[i], turn)[side]
            if not group:
                continue
            b = turn_box(cases.box[i, side], turn)
            pts = np.concatenate(samples(group))
            extent = np.r_[pts.min(0), pts.max(0)]
            mismatch = float(np.max(np.abs(extent - b)))
            # A cut passing through a shared contour is unsafe to reuse.
            if mismatch > 4 or err > 0.11:
                continue
            selected = map_box(group, target, b), donor, float(err)
            break
        if selected is not None:
            return selected
        source = q[side + 1]
        b = turn_box(bounds(cases.raw(turn, source)), turn)
        return map_box(self.read(source), target, b), None, None


def variant_tag(ch):
    # Stable IDs across different subsets. Each of the 92 kana gets
    # its own character variant feature if it has any alternate shapes.
    from kana_data import HIRA, KATA

    return f"cv{(HIRA + KATA).index(ch) + 1:02}"


def build_otf(
    shapes,
    family="Ink Lab Compound",
    notice=None,
    *,
    sequences=None,
    zero_width=(),
    variants=None,
    positions=None,
    vertical=None,
    preserve=False,
    fraction_bits=0,
):
    """Sequences map a character string to a shape key. Internal keys above
    Unicode are deliberately left out of all cmap subtables.

    If requested, snap absolute coordinates on a binary subgrid before
    differencing. All Type 2 relative operands are then exactly representable.
    """
    if fraction_bits not in range(17):
        raise ValueError("CFF fractional precision must be between 0 and 16 bits")
    builder = FontBuilder(1000, isTTF=False)
    builder.font.recalcTimestamp = False
    builder.font["head"].created = builder.font["head"].modified = TIMESTAMP
    cmap = {
        int(u): name_for(int(u)) if u < 0x110000 else "component" + str(u - 0x110000)
        for u in sorted(shapes)
    }
    assert 32 not in cmap
    glyphs = [".notdef", "space", *cmap.values()]
    builder.setupGlyphOrder(glyphs)
    builder.setupCharacterMap({32: "space", **{u: g for u, g in cmap.items() if u <= 0x10FFFF}})
    strings = {}
    metrics = {}
    vmetrics = {}
    for ch, g in [(None, ".notdef"), (None, "space"), *cmap.items()]:
        advance = 0 if ch in zero_width else 500 if g == "space" else 1000
        pen = T2CharStringPen(advance, None, roundTolerance=0.0 if fraction_bits else 0.5)
        bounds_pen = BoundsPen(None)
        if ch is not None:
            draw(shapes[ch], pen, True, True, fraction_bits)
            draw(shapes[ch], bounds_pen, True, True, fraction_bits)
        # The local composer allows moving each individual point. A
        # Type 2 optimizer may coalesce even a short backtracking line.
        strings[g] = pen.getCharString(optimize=not preserve)
        if ch is not None and sum(len(p) for _, p in shapes[ch]) > (
            5000 if fraction_bits else 8000
        ):
            # A severely undertrained image model may yield pure noise.
            # Don't hand the user a font the rasterizer will refuse to load.
            import copy

            program = copy.deepcopy(strings[g])
            program.compile()
            if len(program.bytecode) > 65535:
                raise ValueError("輪郭が複雑すぎます。細かさを下げてください　" + g)
        bounds = bounds_pen.bounds or (0, 0, 0, 880)
        metrics[g] = (advance, round(bounds[0]))
        vmetrics[g] = (0 if ch in zero_width else 1000, 880 - round(bounds[3]))
    ps = family.replace(" ", "") + "-Regular"
    info = dict(FullName=family + " Regular", FamilyName=family, Weight="Regular", version="0.101")
    name = dict(
        familyName=family,
        styleName="Regular",
        fullName=family + " Regular",
        psName=ps,
        uniqueFontIdentifier=ps + "-0.101",
        version="Version 0.101",
    )
    if notice:
        info["Notice"] = notice.encode("ascii", "replace").decode()
        name.update(
            copyright=notice,
            licenseDescription="This Font Software is licensed under the SIL Open Font License, Version 1.1.",
            licenseInfoURL="https://openfontlicense.org/",
        )
    builder.setupCFF(ps, info, strings, {})
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=880, descent=-120, lineGap=0)
    builder.setupVerticalMetrics(vmetrics)
    if positions is not None or vertical:
        builder.setupVerticalOrigins({}, 880)
    builder.setupVerticalHeader(ascent=500, descent=-500, lineGap=0)
    builder.setupNameTable(name)
    builder.setupOS2(
        sTypoAscender=880,
        sTypoDescender=-120,
        sTypoLineGap=0,
        usWinAscent=1160,
        usWinDescent=330,
        fsType=0,
        usWeightClass=400,
    )
    builder.setupPost()
    builder.setupMaxp()
    if sequences or variants or positions or vertical:
        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

        rules = [
            "languagesystem DFLT dflt;",
            "languagesystem kana dflt;",
            "languagesystem hani dflt;",
        ]
        if variants:
            by_character = []
            featurelist = []
            for ch, alternates in sorted(variants.items()):
                if not alternates:
                    continue
                tag = variant_tag(ch)
                other = " ".join(cmap[x] for x in alternates)
                by_character.append(
                    f"feature {tag} {{ sub {cmap[ord(ch)]} from [{other}]; }} {tag};"
                )
                featurelist.append(f"feature {tag};")
            if by_character:
                rules += ["feature aalt {", *featurelist, "} aalt;", *by_character]
        if sequences:
            rules.append("feature ccmp {")
            for seq, key in sequences.items():
                names = " ".join(cmap[ord(t)] for t in seq)
                rules.append(f"sub {names} by {cmap[key]};")
            rules.append("} ccmp;")
        if vertical:
            for tag in ("vert", "vrt2"):
                changes = [f"sub {cmap[c]} by {cmap[g]};" for c, g in vertical.items()]
                rules.extend([f"feature {tag} {{", *changes, f"}} {tag};"])
        if positions:
            # Keep the default full-em advances. Only an explicit request
            # for proportional setting should change the origin or pitch.
            from bearings import integer_shift

            for axis, tag in enumerate(("palt", "vpal")):
                rows = []
                for ch, edges in sorted(positions.items()):
                    before, extra = integer_shift(edges[axis])
                    if not before and not extra:
                        continue
                    v = f"0 {-before} 0 {extra}" if axis else f"{before} 0 {extra} 0"
                    rows.append(f"pos {cmap[ch]} <{v}>;")
                if rows:
                    rules.extend([f"feature {tag} {{", *rows, f"}} {tag};"])
        addOpenTypeFeaturesFromString(builder.font, "\n".join(rules))
    result = BytesIO()
    builder.save(result)
    return result.getvalue()

"""Build the fixed 400 MJ and GJ faces. Do not carry the Pan-CJK EX repertoire."""

from __future__ import annotations

from fontTools import subset
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.otlLib.builder import buildLigatureSubstSubtable, buildLookup
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import replayRecording
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables import otTables as ot

from noto_parts import check, shape

from .repertoire import FACES, HINTS, equivalent, mapping

EM = 4096
ORIGIN = 3605
VERSION = "0.004"
SCALE = EM / 1000


def to_tt(draw):
    """Cubic 1000-em contours to quadratic 4096-em. Error below 0.4 CFF units."""
    out = TTGlyphPen(None)
    q = Cu2QuPen(out, max_err=1.5, reverse_direction=True)
    draw(TransformPen(q, (SCALE, 0, 0, SCALE, 0, 0)))
    return out.glyph(dropImpliedOnCurves=True)


def assembled(components):
    return to_tt(
        lambda pen: replayRecording([op for part in components for op in part], pen)
    )


def replace(font, n, g):
    """Keep advance and vertical origin. Update the bearings of the drawn box."""
    check(font["hmtx"][n][0] == font["vmtx"][n][0] == EM, f"Not a full em {n}")
    g.recalcBounds(None)
    check(
        g.numberOfContours > 0
        and -250 < g.xMin < g.xMax < EM + 250
        and -725 < g.yMin < g.yMax < 3850,
        f"Unexpected extents {n}",
    )
    font["glyf"][n] = g
    font["hmtx"][n] = (EM, g.xMin)
    font["vmtx"][n] = (EM, ORIGIN - g.yMax)


def trim(f, target, added):
    check(
        [(a.axisTag, a.defaultValue) for a in f["fvar"].axes] == [("wght", 400)],
        "Unexpected VF default",
    )
    for tag in ("fvar", "gvar", "avar", "STAT"):
        del f[tag]
    table = f["name"]
    table.names = [r for r in table.names if r.nameID < 256 and r.nameID != 25]
    keep = set(target.values()) - added
    cps = {k[0] for k, v in target.items() if len(k) == 1 and v in keep}
    variations = {v for cp, v in (k for k in target if len(k) == 2)}
    for t in f["cmap"].tables:
        if t.format == 14:
            t.uvsDict = {
                v: [(cp, n) for cp, n in recs if (cp, v) in target]
                for v, recs in t.uvsDict.items()
                if v in variations
            }
    options = subset.Options()
    options.name_IDs = options.name_languages = options.layout_features = ["*"]
    options.notdef_outline = True
    options.hinting = False
    sub = subset.Subsetter(options=options)
    sub.populate(glyphs=keep, unicodes=cps | variations)
    sub.subset(f)
    equivalent({seq: x for seq, x in target.items() if x in keep}, mapping(f))
    f.recalcBBoxes = True


def ccmp(f, ligatures, vertical):
    """The ligature lookup must precede vert. Make it active in every script."""
    table = f["GSUB"].table
    features = table.FeatureList.FeatureRecord
    check(
        [r.FeatureTag for r in features] == ["jp90", "vert"], "Unexpected feature order"
    )
    vert = (
        table.LookupList.Lookup[features[1].Feature.LookupListIndex[0]]
        .SubTable[0]
        .mapping
    )
    check(not vert.keys() & vertical.keys(), "Repeated vertical substitution")
    vert.update(vertical)
    lk = buildLookup([buildLigatureSubstSubtable(ligatures)])
    table.LookupList.Lookup.insert(0, lk)
    table.LookupList.LookupCount += 1
    for r in features:
        r.Feature.LookupListIndex = [i + 1 for i in r.Feature.LookupListIndex]
    record = ot.FeatureRecord()
    record.FeatureTag = "ccmp"
    record.Feature = ot.Feature()
    record.Feature.LookupListIndex = [0]
    record.Feature.LookupCount = 1
    record.Feature.FeatureParams = None
    features.insert(0, record)
    table.FeatureList.FeatureCount += 1
    for r in table.ScriptList.ScriptRecord:
        script = r.Script
        for lang in [script.DefaultLangSys, *[s.LangSys for s in script.LangSysRecord]]:
            if lang:
                check(lang.ReqFeatureIndex == 0xFFFF, "Unexpected required features")
                lang.FeatureIndex = [0] + [i + 1 for i in lang.FeatureIndex]
                lang.FeatureCount = len(lang.FeatureIndex)


def rotations(cmap):
    """Quarter-turn arrows and supported box-drawing characters for tategaki."""
    vertical = {}
    for ring in (
        "←↑→↓",
        "⇦⇧⇨⇩",
        "─│",
        "━┃",
        "┌┐┘└",
        "┏┓┛┗",
        "├┬┤┴",
        "┝┰┥┸",
        "┠┯┨┷",
        "┣┳┫┻",
        "┿╂",
    ):
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            vertical[cmap[ord(a)]] = cmap[ord(b)]
    check(len(vertical) == 38, "Missing box-drawing character")
    return vertical


def combine_pup(base, target, noto, shaper):
    f = base.mj
    ref = base.gj
    source = ref.getBestCmap()
    add = {}
    ligatures = {}
    vertical = {}
    order = f.getGlyphOrder().copy()
    charstrings = noto.getGlyphSet()
    noto_order = noto.getGlyphOrder()
    pairs = {}
    for k, p in base.pairs.items():
        dest = target[p,]
        ligatures[tuple(target[cp,] for cp in k)] = dest
        x = source[p]
        check(not ref["glyf"][x].isComposite(), "Need decomposed PUP")
        f["glyf"][dest] = ref["glyf"][x]
        for tag in ("hmtx", "vmtx"):
            f[tag][dest] = ref[tag][x]
        order.append(dest)
        add[p] = dest
        a, b = [shape(shaper, noto_order, k, d) for d in ("ltr", "ttb")]
        if (
            len(a) == len(b) == 1
            and a[0][0] != b[0][0]
            and (a[0][1], b[0][2]) == (1000, -1000)
        ):
            cid, vcid = a[0][0], b[0][0]
            check(".notdef" not in (cid, vcid), "Bad PUP")
            replace(f, dest, to_tt(charstrings[cid].draw))
            name = dest + ".vert"
            order.append(name)
            vertical[dest] = name
            for tag in ("hmtx", "vmtx"):
                f[tag][name] = (EM, 0)
            replace(f, name, to_tt(charstrings[vcid].draw))
            pairs[p] = (cid, vcid)
    check(
        len(ligatures) == 202 and len(vertical) == 14 and 0x100242 in pairs,
        "PUP mismatch",
    )
    vertical.update(rotations(f.getBestCmap()))
    ccmp(f, ligatures, vertical)
    for cp in HINTS:
        name = target[cp,]
        order.append(name)
        add[cp] = name
        f["glyf"][name] = TTGlyphPen(None).glyph()
        f["hmtx"][name] = (EM, 0)
        f["vmtx"][name] = (EM, ORIGIN)
    check(
        len(order) == len(set(order)) == len(f["glyf"].glyphs) < 65536, "Glyph budget"
    )
    f.setGlyphOrder(order)
    f["maxp"].numGlyphs = len(order)
    for t in f["cmap"].tables:
        if t.isUnicode() and t.format in (4, 12):
            t.cmap.update(
                {cp: n for cp, n in add.items() if cp < 0x10000 or t.format == 12}
            )
    f["OS/2"].recalcUnicodeRanges(f)
    equivalent(target, mapping(f))
    return pairs


def share_pup(base, targets, pairs):
    """A PUP entered with either Gothic face must draw the same ink and rotate alike."""
    if base.style != "Sans":
        return
    mj, gj = base.mj, base.gj
    order = gj.getGlyphOrder().copy()
    substitutions = []
    for cp in base.pairs.values():
        source = targets[0][cp,]
        dest = targets[1][cp,]
        for suffix in ("", ".vert") if cp in pairs else ("",):
            if suffix:
                order.append(dest + suffix)
                substitutions.append(f"sub {dest} by {dest}{suffix};")
            for tag in ("glyf", "hmtx", "vmtx"):
                gj[tag][dest + suffix] = mj[tag][source + suffix]
    check("GSUB" not in gj and len(substitutions) == 14, "Unexpected GJ layout")
    gj.setGlyphOrder(order)
    gj["maxp"].numGlyphs = len(order)
    addOpenTypeFeaturesFromString(
        gj, "feature vert { " + " ".join(substitutions) + " } vert;"
    )
    equivalent(targets[1], mapping(gj))


def stamp(font, style, index):
    suffix = " GJ Face" if index else ""
    family = f"Bunsen Study {style}{suffix}"
    jp = (
        "文選試作"
        + ("ゴシック" if style == "Sans" else "明朝")
        + (" GJ面" if index else "")
    )
    ps = family.replace(" ", "") + "-Regular"
    for rec in font["name"].names:
        name = jp if (rec.platformID, rec.langID) == (3, 0x411) else family
        v = {
            1: name,
            3: f"{VERSION};MOJI;{ps}",
            4: name + " Regular",
            5: "Version " + VERSION,
            6: ps,
            10: "Independent OFL study. See NOTICE.txt and OFL.txt.",
        }.get(rec.nameID)
        if v is not None:
            rec.string = v.encode(rec.getEncoding())
    font["head"].fontRevision = float(VERSION)
    font["head"].modified = 3881401200
    check(font["OS/2"].usWeightClass == 400, f"Expected Regular in {FACES[index]}")


def prepare(base, targets, noto, shaper):
    added = {targets[0][p,] for p in (*base.pairs.values(), *HINTS)}
    trim(base.mj, targets[0], added)
    pairs = combine_pup(base, targets[0], noto, shaper)
    trim(base.gj, targets[1], set())
    for i, f in enumerate((base.mj, base.gj)):
        stamp(f, base.style, i)
    copyright_notice = noto["name"].getDebugName(0)
    credit(base.mj, copyright_notice)
    if base.style == "Sans":
        credit(base.gj, copyright_notice)
    return pairs


def credit(font, text):
    for record in font["name"].names:
        if record.nameID == 0 and text not in record.toUnicode():
            record.string = (record.toUnicode() + " " + text).encode(
                record.getEncoding()
            )

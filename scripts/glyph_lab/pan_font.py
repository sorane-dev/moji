"""Compile an isolated image-derived study family. Never writes release files."""

import argparse
import logging
from collections import Counter
from pathlib import Path
from time import monotonic

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem
from motion_font import REGIONS
from motion_geometry import ASCENT, UPEM
from pan_axis import displacements
from pan_codec import cid, program
from pan_gj import approved
from pan_plan import FILES, GROUPS, SIZES, digest, reach, read, sources, store, vertical
from pan_shapes import WIDTH, chunk_read

WEIGHTS = {300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
JAPANESE = {"Mincho": "文選明朝", "Gothic": "文選ゴシック"}
DATE = 3849120000


def prefix(style, group):
    return f"Bunsen{style}Study-{group}"


def licence(root, style, group, *, blend=False, kage=False):
    # Originals, licence texts and replace/revert instructions live with
    # the separate local editions. Never copy the release clean-room notice.
    own = "Copyright (c) 2026 moji contributors. Glyph data: Copyright 2009 GlyphWiki Project."
    if kage:
        return (
            own,
            (Path(__file__).resolve().parents[2] / "OFL.txt").read_text(),
            "https://openfontlicense.org/",
        )
    if blend:
        from pan_open import verified

        files = verified(root)
        with TTFont(files["serif"], lazy=True) as orig:
            own += " " + orig["name"].getDebugName(0)
        return own, files["terms"].read_text(), "https://openfontlicense.org/"
    if style == "Mincho" and group == "MJ":
        return (
            own + " Includes material based on IPAmj Mincho 006.01.",
            "IPA Font License Agreement v1.0. Local study. See IPA_Font_License_Agreement_v1.0.txt.",
            "https://moji.or.jp/mojikiban/font/",
        )
    if group == "GJ":
        ac = (root / "proof2706/OFL.txt").read_text()
        return own + " " + " ".join(ac.splitlines()[:2]), ac, "https://openfontlicense.org/"
    if style == "Gothic" or group == "EX":
        from pan_targets import noto
        from pan_teacher import variable

        src = noto(root) if style == "Gothic" else variable(root, "Mincho")
        with TTFont(src, lazy=True) as orig:
            own += " " + orig["name"].getDebugName(0)
        return (
            own,
            (
                src.parent / "LICENSE" if style == "Mincho" else root / "pan/sources/sans/LICENSE"
            ).read_text(),
            "https://openfontlicense.org/",
        )
    return (
        own,
        (Path(__file__).resolve().parents[2] / "OFL.txt").read_text(),
        "https://openfontlicense.org/",
    )


def naming(fb, root, style, group, variable, *, blend=False, kage=False, flow=False):
    family = f"Bunsen {style} Blend {group}" if blend else f"Bunsen {style} Study {group}"
    jp = f"{JAPANESE[style]} 混植試作 {group}" if blend else f"{JAPANESE[style]} 試作 {group}"
    if kage:
        family = f"Bunsen {style} Kage {group}"
        jp = f"{JAPANESE[style]} KAGE試作 {group}"
    if flow:
        family = f"Bunsen {style} Flow {group}"
        jp = f"{JAPANESE[style]} 輪郭補正試作 {group}"
    ps = family.replace(" ", "")
    copyright, info, link = licence(root, style, group, blend=blend, kage=kage)
    fb.setupNameTable(
        {
            0: copyright,
            1: {"en": family, "ja": jp},
            2: "Regular",
            3: "0.902;MOJI;" + ps + ("-VF" if variable else "-Regular"),
            4: {"en": family + " Regular", "ja": jp + " Regular"},
            5: "Version 0.902",
            6: ps + "-Regular",
            8: "moji project",
            10: (
                (
                    (
                        "Bunsen v0.9.0 and GlyphWiki KAGE"
                        if kage
                        else "Bunsen v0.9.0, GlyphWiki KAGE and Noto Serif CJK JP"
                    )
                    + (
                        ". Rebuilt contours with a learned weight axis."
                        if variable
                        else ". Rebuilt regular contours."
                    )
                )
                if kage or blend
                else "Local raster-recovery trial and learned weight axis. Distinct from the published KAGE edition."
            ),
            13: info,
            14: link,
        },
        mac=False,
    )
    if flow:
        fb.font["name"].setName(
            "Local study. Bunsen v0.9.0 and GlyphWiki KAGE, "
            "with contour adjustments learned from Noto Serif CJK JP.",
            10,
            3,
            1,
            0x409,
        )
    if variable:
        fb.font["name"].setName(ps, 25, 3, 1, 0x409)
        fb.setupFvar(
            [("wght", 300, 400, 700, "Weight")],
            [
                dict(location={"wght": w}, stylename=name, postscriptfontname=ps + "-" + name)
                for w, name in WEIGHTS.items()
            ],
        )
        fb.setupStat(
            [
                dict(
                    tag="wght",
                    name="Weight",
                    ordering=0,
                    values=[
                        dict(value=w, name=name, flags=2 if w == 400 else 0) for w, name in WEIGHTS.items()
                    ],
                )
            ]
        )
    return ps, family


def layout(root, style, group, entries, sample, *, blend=False, kage=False, edits=()):
    index = GROUPS.index(group)
    source = sources(root)[style]
    if digest(source) != FILES[style][1]:
        raise ValueError("changed baseline")
    font = TTFont(source, lazy=True, fontNumber=index, recalcTimestamp=False, recalcBBoxes=False)
    names = font.getGlyphOrder()
    if len(names) != SIZES[index] or (not sample and len(names) != len(entries)):
        raise ValueError("wrong glyph count")
    # Preserve all encoded sequences and layout features by keeping the
    # original CID order, including non-encoded alternate forms.
    for key in font.keys()[1:]:
        if key not in ("CFF ", "name"):
            _ = font[key]
    del font["CFF "]
    del font["name"]
    scale_upem(font, UPEM)
    active = names[: len(entries)]
    fb = FontBuilder(font=font)
    if sample:
        for k in ("GPOS", "GSUB"):
            if k in font:
                del font[k]
        font.setGlyphOrder(active)
        font["maxp"].numGlyphs = len(active)
        fb.setupCharacterMap(
            {seq[0]: active[x["gid"]] for x in entries for seq in x["codes"] if len(seq) == 1}
        )
        for name in names[len(active) :]:
            del font["hmtx"].metrics[name]
            del font["vmtx"].metrics[name]
    # Respect the source advance when changing the source of Latin and kana.
    # Full-width CJK remains exactly one em.
    if blend:
        import freetype as ft
        from pan_open import verified
        from pan_teacher import faces

        # The default master of Noto Serif CJK JP is 200. Read HVAR at 400.
        orig = faces(verified(root)["serif"], style)[400]
        for name, row in zip(active, entries, strict=True):
            if row["source"] == "serif":
                orig.load_glyph(row["ref"], ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING)
                adv = orig.glyph.advance.x
                font["hmtx"].metrics[name] = round(adv * UPEM / orig.units_per_EM), 0
    elif not kage and group == "MJ" and style == "Mincho":
        with TTFont(sources(root)["mj"], lazy=True) as orig:
            h = orig["hmtx"].metrics
            original_order = orig.getGlyphOrder()
            for name, row in zip(active, entries, strict=True):
                if row["source"] == "mj":
                    adv = h[original_order[row["ref"]]][0]
                    font["hmtx"].metrics[name] = round(adv * UPEM / orig["head"].unitsPerEm), 0
    if style == "Gothic" and group in ("MJ", "EX"):
        from pan_targets import noto, targets

        direct = targets(root, group, edits)
        with TTFont(noto(root), lazy=True) as orig:
            h = orig["hmtx"].metrics
            original_order = orig.getGlyphOrder()
            for gid, ref in direct.items():
                if gid >= len(active):
                    continue
                width = h[original_order[ref]][0]
                font["hmtx"].metrics[active[gid]] = round(width * UPEM / orig["head"].unitsPerEm), 0
    font["head"].fontRevision = 0.902
    font["head"].created = font["head"].modified = DATE
    font["head"].flags &= ~2
    font["OS/2"].usWeightClass = 400
    font["OS/2"].fsType = 0
    font["OS/2"].achVendID = "MOJI"
    return fb, active


def overrides(base, style, group, plan_sha, edits):
    folders = []
    for folder in edits:
        if not folder or Path(folder).name != folder:
            raise ValueError("expected edit directory name")
        index = read(base / folder / "index.json")
        cfg = index["config"]
        if cfg["plan"] != plan_sha or (cfg["style"], cfg["group"]) != (style, group):
            raise ValueError("attempt to apply unrelated edits")
        folders.append((base / folder, index))
    return folders


def overlays(folders, raw, start):
    selected = {}
    for folder, index in folders:
        if raw.name not in index["files"]:
            continue
        file = folder / raw.name
        if digest(file) != index["files"][raw.name]:
            raise ValueError("changed edit file")
        doc = chunk_read(file)
        if doc["config"] != index["config"]:
            raise ValueError("inconsistent recipe")
        for row in doc["rows"]:
            k = row["gid"]
            axis_only = index["config"].get("axis_only", False)
            if k in selected and axis_only and selected[k]["loops"] != row["loops"]:
                raise ValueError("a motion repair changed the regular")
            if not start <= k < start + WIDTH or (k in selected and not axis_only) or not row["loops"]:
                raise ValueError(f"ambiguous edit {k}")
            selected[k] = dict(row, _axis_only=axis_only and k not in selected)
    return selected


def records(root, style, group, limit, variable, edits=(), *, slices=None):
    base = root / "pan" / style / group
    plan = root / f"pan/plan-{group}.json"
    entries = read(plan)["rows"]
    locked = approved(root)[1] if (style, group) == ("Mincho", "GJ") and variable else {}
    plan_sha = digest(plan)
    folders = overrides(base, style, group, plan_sha, edits)
    for start in range(0, limit, WIDTH):
        if slices is not None and start not in slices:
            continue
        raw = base / "regular" / f"{start:05}.json.gz"
        doc = chunk_read(raw)
        if doc["config"]["plan"] != plan_sha or doc["config"]["style"] != style:
            raise ValueError("invalid input geometry")
        if variable:
            data, meta = displacements(base / "axis" / f"{start:05}.npz")
            if meta["input"]["regular"] != digest(raw):
                raise ValueError("axis for different character")
        changes = overlays(folders, raw, start)
        for i, row in enumerate(doc["rows"], start):
            if i >= limit:
                return
            if i != row["gid"] or row["kind"] == "retry":
                raise ValueError(f"unresolved {group} {i}")
            if i in changes:
                if row["kind"] in ("space", "notdef", "approved"):
                    raise ValueError(f"immutable {group} {i}")
                edit = changes.pop(i)
                if edit.pop("_axis_only") and row["loops"] != edit["loops"]:
                    raise ValueError("different regular shape")
                yield edit, edit["moves"] if variable else None
                continue
            moves = None
            if variable:
                if row["kind"] == "approved":
                    slot, v = locked[entries[i]["id"]]
                    if slot != row["slot"]:
                        raise ValueError("changed approved slot")
                    moves = v.tolist()
                elif row["kind"] in ("notdef", "space"):
                    n = sum(t.count(1) for t, xy in row["loops"])
                    moves = [[[0, 0]] * 3] * n
                else:
                    if i not in data:
                        raise ValueError(f"unresolved axis {group} {i}")
                    moves = data[i].tolist()
            yield row, moves
        if changes:
            raise ValueError("edit outside actual glyph set")


def compile_face(root, style, group, variable, sample=0, *, output=None, edits=()):
    start = monotonic()
    plan = root / f"pan/plan-{group}.json"
    spec = read(plan)
    entries = spec["rows"]
    blend = kage = False
    if "edition" in spec:
        from pan_open import CANDIDATE, KAGE, verified

        blend = spec["edition"] == CANDIDATE
        kage = spec["edition"] == KAGE
        if not (kage or blend) or (style, group) != ("Mincho", "MJ"):
            raise ValueError("unrecognized edition")
        verified(root, spec["edition"])
        if "direct" in edits:
            from pan_direct import witness

            witness(root, edits)
        if blend:
            from pan_open_extra import effective

            entries = effective(root, spec, edits)
        if kage and any(r["source"] not in ("release", "space") for r in entries):
            raise ValueError("non-KAGE source in KAGE plan")
    flow = "flow" in edits
    if flow:
        if not kage or list(edits) != ["direct", "flow"]:
            raise ValueError("unrecognized learned overlay")
        data = read(root / "pan" / style / group / "flow/index.json")
        if (
            data["config"]["base_edits"]["direct"]
            != digest(root / "pan" / style / group / "direct/index.json")
            or data["summary"]["changed"] != len(data["changed"])
            or not data["changed"]
        ):
            raise ValueError("unverified base for learned overlay")
    if sample:
        entries = entries[:sample]
    count = len(entries)
    fb, names = layout(root, style, group, entries, bool(sample), blend=blend, kage=kage, edits=edits)
    f = fb.font
    ps, family = naming(fb, root, style, group, variable, blend=blend, kage=kage, flow=flow)
    h = f["hmtx"].metrics
    v = f["vmtx"].metrics
    chars = {}
    report = Counter()
    left = bottom = right = top = 0
    rsb = lower = UPEM
    for name, (item, moves) in zip(names, records(root, style, group, count, variable, edits), strict=True):
        if blend or kage:
            row = entries[item["gid"]]
            expected = {"space": "space", "serif": "serif", "release": "kage" if item["gid"] else "notdef"}[
                row["source"]
            ]
            if item["kind"] != expected:
                raise ValueError("inconsistent source for blended face")
        points = [pt for _, xy in item["loops"] for pt in xy]
        width = h[name][0]
        height = v[name][0]
        if points:
            xs, ys = zip(*points, strict=True)
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            left, bottom = min(left, x0), min(bottom, y0)
            right, top = max(right, x1), max(top, y1)
            rsb = min(rsb, width - x1)
            lower = min(lower, y0 - ASCENT + height)
            h[name] = (width, x0)
            v[name] = (height, ASCENT - y1)
        else:
            if item["kind"] != "space":
                raise ValueError("silent blank")
            h[name] = width, 0
            v[name] = height, 0
        encoded = program(item["loops"], width, moves)
        chars[name] = T2CharString(bytecode=encoded)
        report[item["kind"]] += 1
        if len(chars) % 4096 == 0:
            print(
                style,
                group,
                "variable" if variable else "regular",
                len(chars),
                round(monotonic() - start, 1),
                flush=True,
            )
    box = left, bottom, right, top
    if variable:
        fb.setupCFF2(chars, regions=REGIONS)
    else:
        cid(fb, ps, family, chars, box)
    head = f["head"]
    head.xMin, head.yMin, head.xMax, head.yMax = box
    hhea = f["hhea"]
    hhea.advanceWidthMax = max(x[0] for x in h.values())
    hhea.minLeftSideBearing = left
    hhea.minRightSideBearing = rsb
    hhea.xMaxExtent = right
    vhea = f["vhea"]
    vhea.advanceHeightMax = max(x[0] for x in v.values())
    vhea.minTopSideBearing = ASCENT - top
    vhea.minBottomSideBearing = lower
    vhea.yMaxExtent = ASCENT - bottom
    f["OS/2"].usWinAscent = max(f["OS/2"].usWinAscent, top)
    f["OS/2"].usWinDescent = max(f["OS/2"].usWinDescent, -bottom)
    path = output or root / "pan" / style / ("smoke" if sample else "fonts") / (
        prefix(style, group) + ("-VF" if variable else "") + ".otf"
    )
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    f.save(tmp)
    f.close()
    with (
        TTFont(tmp, lazy=True) as result,
        TTFont(sources(root)[style], fontNumber=GROUPS.index(group), lazy=True) as ref,
    ):
        if len(result.getGlyphOrder()) != count or ("CFF2" in result) != variable:
            raise ValueError("incomplete export")
        if not sample and (reach(ref) != reach(result) or vertical(ref) != vertical(result)):
            raise ValueError("layout mapping changed")
    tmp.replace(path)
    doc = dict(
        font=path.name,
        sha=digest(path),
        plan=digest(plan),
        bytes=path.stat().st_size,
        count=count,
        source=dict(report),
        sample=bool(sample),
        style=style,
        group=group,
        variable=variable,
        edits={name: digest(root / "pan" / style / group / name / "index.json") for name in edits},
    )
    if blend or kage:
        doc["edition"] = spec["edition"]
    store(path.with_suffix(".json"), doc)
    print(path.name, doc["bytes"], doc["count"], dict(report), round(monotonic() - start, 1), flush=True)
    return path


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=JAPANESE)
    p.add_argument("group", choices=GROUPS)
    p.add_argument("--variable", action="store_true")
    p.add_argument("--sample", type=int, default=0)
    p.add_argument("--edits", nargs="+", default=[])
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    compile_face(**vars(p.parse_args()))

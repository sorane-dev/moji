"""Build v0.14.0 Bunsen variable collections with JIS X 0213:2004 defaults,
GSUB jp90 switching, and full backward-compatible Plane-16 PUP mappings.

The v0.13.0 collections and builders remain untouched. This post-processor
reads the four frozen v0.13.0 OTCs, edits only cmap/GSUB/OS/2/name/head on MJ
faces (plus native variable quadratic combining-PUP glyphs composed strictly
from KAGE MJ's own OFL glyf+gvar on KAGE GJ faces), and copies every other
table byte-for-byte.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from compact_collection import combine, inspect
from duo_otc import digest, install, require

REPO_ROOT = Path(__file__).resolve().parents[2]
PREV_VERSION = "0.13.0"
VERSION = "0.14.0"
MAX_OTC_BYTES = 128_000_000

DEFAULT_OVERRIDES_PATH = REPO_ROOT / "data" / "jisx0213-default-overrides.json"
DEFAULT_PUP_PATH = REPO_ROOT / "data" / "backward-compat-pup.json"


@dataclass(frozen=True)
class Edition:
    label: str
    english: str
    filename: str
    source_sha: str
    style: str  # "Duo", "Mincho", or "Gothic"

    @property
    def groups(self) -> tuple[str, ...]:
        return ("MJ", "GJ") if self.style == "Duo" else ("MJ", "GJ", "EX")

    @property
    def is_duo(self) -> bool:
        return self.style == "Duo"

    def family(self, group: str, japanese: bool = False) -> str:
        require(group in self.groups, f"face {group} absent from {self.filename}")
        if japanese:
            return self.label + ("" if group == "MJ" else f" {group}面")
        return self.english + ("" if group == "MJ" else f" {group} Face")


EDITIONS: tuple[Edition, ...] = (
    Edition(
        "文選明朝",
        "Bunsen Mincho",
        "BunsenMincho-VF.otc",
        "bc644fccc67eac8f990e0bb88d471231758ed5fc9a3326e6af5763fbce520465",
        "Duo",
    ),
    Edition(
        "文選明朝 画面版",
        "Bunsen Mincho Screen",
        "BunsenMinchoScreen-VF.otc",
        "c214ffe24aa3e8369cc54b493c8550dcb3979bd57aa0783fe206d19cf407a2d7",
        "Duo",
    ),
    Edition(
        "文選KAGE明朝",
        "Bunsen KAGE Mincho",
        "BunsenKAGEMincho-VF.otc",
        "d13645227a11a522aa4fc13b69b807c780efe128ec05c9c11509fb847f84f6d6",
        "Mincho",
    ),
    Edition(
        "文選KAGEゴシック",
        "Bunsen KAGE Gothic",
        "BunsenKAGEGothic-VF.otc",
        "86c9714b5054a50c8e720f5b5f61d344597c6fd2a0e70b5c4ed7c3cfaf2c6b68",
        "Gothic",
    ),
)


def parse_cp(text: str) -> int:
    s = text.strip()
    if s.startswith(("U+", "u+")):
        s = s[2:]
    return int(s, 16)


def parse_ivs(text: str) -> tuple[int, int]:
    parts = text.strip().split()
    require(len(parts) == 2, f"invalid IVS string: {text!r}")
    return (parse_cp(parts[0]), parse_cp(parts[1]))


def parse_kage_seq(kage_name: str) -> tuple[int, ...]:
    out = []
    for tok in kage_name.split("-"):
        require(tok.startswith("u"), f"unexpected kage token: {kage_name!r}")
        out.append(int(tok[1:], 16))
    return tuple(out)


def load_tables(
    overrides_path: Path = DEFAULT_OVERRIDES_PATH,
    pup_path: Path = DEFAULT_PUP_PATH,
) -> tuple[dict, dict]:
    ov = json.loads(overrides_path.read_text(encoding="utf-8"))
    pup = json.loads(pup_path.read_text(encoding="utf-8"))
    return ov, pup


def bump_version_names(font) -> None:
    names = font["name"]
    new_ver = f"Version {VERSION}"
    old_ver = f"Version {PREV_VERSION}"
    touched = 0
    for rec in names.names:
        if rec.nameID in (3, 5):
            text = rec.toUnicode()
            if old_ver in text:
                updated = text.replace(old_ver, new_ver)
                rec.string = updated.encode(rec.getEncoding())
                touched += 1
            elif rec.nameID == 5:
                rec.string = new_ver.encode(rec.getEncoding())
                touched += 1
    require(touched >= 2, f"expected at least name IDs 3 and 5 updated, got {touched}")
    font["head"].fontRevision = float(VERSION.rsplit(".", 1)[0])


def snapshot_format14(font) -> tuple[dict[tuple[int, int], str], dict[int, int]]:
    cmap = font["cmap"]
    best = cmap.getBestCmap()
    f14_tables = [t for t in cmap.tables if t.format == 14]
    require(len(f14_tables) == 1, f"expected 1 cmap format 14 subtable, got {len(f14_tables)}")
    uvs_map: dict[tuple[int, int], str] = {}
    for vs, entries in f14_tables[0].uvsDict.items():
        for cp, gname in entries:
            resolved = best[cp] if gname is None else gname
            uvs_map[(cp, vs)] = resolved
    return uvs_map, dict(best)


def rebuild_format14(f14_table, uvs_map: dict[tuple[int, int], str], new_best: dict[int, int]) -> None:
    by_vs: dict[int, list[tuple[int, str | None]]] = {}
    for (cp, vs), gname in sorted(uvs_map.items(), key=lambda item: (item[0][1], item[0][0])):
        val = None if new_best.get(cp) == gname else gname
        by_vs.setdefault(vs, []).append((cp, val))
    f14_table.uvsDict = by_vs


def update_unicode_cmaps(font, updates: dict[int, str]) -> None:
    cmap = font["cmap"]
    for sub in cmap.tables:
        if sub.format == 4:
            for cp, gname in updates.items():
                if cp <= 0xFFFF:
                    sub.cmap[cp] = gname
        elif sub.format == 12:
            sub.cmap.update(updates)
        elif sub.format == 14:
            continue
        elif sub.isUnicode():
            for cp, gname in updates.items():
                if sub.format in (0, 6) and cp > 0xFFFF:
                    continue
                sub.cmap[cp] = gname


def collect_duo_ccmp_ligatures(font) -> dict[tuple[str, ...], str]:
    gsub = font["GSUB"].table
    lig_map: dict[tuple[str, ...], str] = {}
    for fr in gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag != "ccmp":
            continue
        for li in fr.Feature.LookupListIndex:
            lk = gsub.LookupList.Lookup[li]
            if lk.LookupType == 4:
                for st in lk.SubTable:
                    for first, ligs in st.ligatures.items():
                        for lig in ligs:
                            lig_map[(first, *lig.Component)] = lig.LigGlyph
    return lig_map


def insert_gsub_jp90(font, pairs: dict[str, str]) -> None:
    """Insert an ASCII-sorted `jp90` SingleSubst feature wired to every script/langsys."""
    from fontTools.ttLib.tables import otTables

    require(bool(pairs), "jp90 pairs must be non-empty")
    gsub = font["GSUB"].table
    existing_tags = {fr.FeatureTag for fr in gsub.FeatureList.FeatureRecord}
    require("jp90" not in existing_tags, "GSUB already contains jp90")

    # Build a new SingleSubst lookup (format 2 via fontTools compiler).
    new_lookup_index = len(gsub.LookupList.Lookup)
    subtable = otTables.SingleSubst()
    subtable.mapping = dict(pairs)
    lookup = otTables.Lookup()
    lookup.LookupType = 1
    lookup.LookupFlag = 0
    lookup.SubTable = [subtable]
    lookup.SubTableCount = 1
    gsub.LookupList.Lookup.append(lookup)
    gsub.LookupList.LookupCount = len(gsub.LookupList.Lookup)

    # Insert one jp90 FeatureRecord in strict ASCII-sorted position.
    feat = otTables.Feature()
    feat.FeatureParams = None
    feat.LookupListIndex = [new_lookup_index]
    feat.LookupCount = 1
    new_fr = otTables.FeatureRecord()
    new_fr.FeatureTag = "jp90"
    new_fr.Feature = feat

    old_records = list(gsub.FeatureList.FeatureRecord)
    insert_pos = len(old_records)
    for i, fr in enumerate(old_records):
        if fr.FeatureTag > "jp90":
            insert_pos = i
            break

    # Remap all old feature indices >= insert_pos by +1.
    def remap_langsys(langsys) -> None:
        if langsys is None:
            return
        new_indices = [
            idx + 1 if idx >= insert_pos else idx for idx in langsys.FeatureIndex
        ]
        new_indices.append(insert_pos)
        new_indices.sort()
        langsys.FeatureIndex = new_indices
        langsys.FeatureCount = len(new_indices)

    new_records = old_records[:insert_pos] + [new_fr] + old_records[insert_pos:]
    gsub.FeatureList.FeatureRecord = new_records
    gsub.FeatureList.FeatureCount = len(new_records)

    for sr in gsub.ScriptList.ScriptRecord:
        remap_langsys(sr.Script.DefaultLangSys)
        for lr in sr.Script.LangSysRecord:
            remap_langsys(lr.LangSys)

    # Verify FeatureList remains strictly non-decreasing ASCII order.
    tags = [fr.FeatureTag for fr in gsub.FeatureList.FeatureRecord]
    require(tags == sorted(tags), f"FeatureList tags not sorted: {tags}")


def write_rebuilt_sfnt(source_font, dest_path: Path, dirty_tags: set[str]) -> None:
    from fontTools.ttLib.sfnt import SFNTWriter

    with dest_path.open("w+b") as stream:
        writer = SFNTWriter(stream, len(source_font.reader.tables), source_font.sfntVersion)
        for tag in source_font.reader.tables:
            writer[tag] = (
                source_font[tag].compile(source_font)
                if tag in dirty_tags
                else source_font.reader[tag]
            )
        writer.close()


def transform_mj_face(source: Path, edition: Edition, overrides: dict, pup: dict, dest: Path) -> dict:
    from fontTools.ttLib import TTFont

    with TTFont(source, fontNumber=0, lazy=False, recalcTimestamp=False, recalcBBoxes=False) as f:
        uvs_map, old_best = snapshot_format14(f)

        def resolve_uvs(ivs_str: str | None) -> str:
            require(ivs_str is not None, "missing IVS key")
            g = uvs_map.get(parse_ivs(ivs_str))
            require(g is not None, f"unresolved IVS {ivs_str} in {edition.filename}")
            return g

        cmap_updates: dict[int, str] = {}
        for ov in overrides["default_overrides"]:
            cp = parse_cp(ov["codepoint"])
            from_g = resolve_uvs(ov["from_ivs"])
            to_g = resolve_uvs(ov["to_ivs"])
            require(from_g != to_g, f"no-op override for {ov['codepoint']}")
            require(
                old_best.get(cp) == from_g,
                f"{edition.filename}: U+{cp:04X} expected old default {from_g}, got {old_best.get(cp)}",
            )
            cmap_updates[cp] = to_g

        jp90_pairs: dict[str, str] = {}
        for sub in overrides["jp90_substitutions"]:
            from_g = resolve_uvs(sub["from_ivs"])
            to_g = resolve_uvs(sub["to_ivs"])
            require(from_g != to_g, f"no-op jp90 for {sub['from_post_name']}")
            require(
                from_g not in jp90_pairs or jp90_pairs[from_g] == to_g,
                f"conflicting jp90 source {from_g}",
            )
            jp90_pairs[from_g] = to_g

        # Backward-compatible MJ PUP (0 new glyphs)
        mj_pup_count = 0
        for entry in pup["mj_pup"]:
            p_cp = parse_cp(entry["pup"])
            require(p_cp not in old_best, f"mj_pup collision U+{p_cp:06X}")
            g = resolve_uvs(entry["ivs"])
            cmap_updates[p_cp] = g
            mj_pup_count += 1

        # Duo only: map 202 combining PUP codepoints to existing GSUB ccmp ligatures (0 new glyphs).
        comb_pup_count = 0
        if edition.is_duo:
            lig_map = collect_duo_ccmp_ligatures(f)
            for entry in pup["combining_pup"]:
                p_cp = parse_cp(entry["pup"])
                require(p_cp not in old_best, f"combining_pup collision U+{p_cp:06X}")
                seq_cps = parse_kage_seq(entry["kage_name"])
                seq_gnames = tuple(old_best[c] for c in seq_cps)
                lg = lig_map.get(seq_gnames)
                require(lg is not None, f"missing Duo ccmp ligature for {entry['kage_name']}")
                cmap_updates[p_cp] = lg
                comb_pup_count += 1

        update_unicode_cmaps(f, cmap_updates)
        new_best = f["cmap"].getBestCmap()
        f14 = [t for t in f["cmap"].tables if t.format == 14][0]
        rebuild_format14(f14, uvs_map, new_best)

        insert_gsub_jp90(f, jp90_pairs)

        os2 = f["OS/2"]
        os2.ulUnicodeRange3 |= 1 << 26  # Bit 90: Supplementary PUA-A/B
        os2.usLastCharIndex = 0xFFFF
        os2.usMaxContext = max(os2.usMaxContext, 1)

        bump_version_names(f)

        dirty = {"cmap", "GSUB", "OS/2", "name", "head"}
        write_rebuilt_sfnt(f, dest, dirty)

        return {
            "defaultOverrides": len(overrides["default_overrides"]),
            "jp90Pairs": len(jp90_pairs),
            "mjPupMapped": mj_pup_count,
            "combiningPupMapped": comb_pup_count,
        }


def copy_version_only_face(source: Path, index: int, dest: Path) -> None:
    from fontTools.ttLib import TTFont

    with TTFont(source, fontNumber=index, lazy=True, recalcTimestamp=False, recalcBBoxes=False) as f:
        bump_version_names(f)
        write_rebuilt_sfnt(f, dest, {"name", "head"})


def _expand_glyph_variation_deltas(glyf_table, gvar_table, gname: str) -> dict[tuple, list[tuple[float, float]]]:
    """Expand every TupleVariation for a simple glyph into full per-point deltas using IUP."""
    from fontTools.varLib.iup import iup_delta

    gl = glyf_table[gname]
    coords, end_pts, _flags = gl.getCoordinates(glyf_table)
    n_pts = len(coords)
    base_pts = [(float(x), float(y)) for x, y in coords]
    out: dict[tuple, list[tuple[float, float]]] = {}
    for tv in gvar_table.variations.get(gname, []):
        axes_key = tuple(sorted(tv.axes.items()))
        raw = list(tv.coordinates[:n_pts])
        if len(raw) < n_pts:
            raw.extend([None] * (n_pts - len(raw)))
        if any(p is None for p in raw):
            expanded = iup_delta(raw, base_pts, end_pts)
        else:
            expanded = raw
        out[axes_key] = [(float(dx), float(dy)) for dx, dy in expanded]
    return out


def compute_component_offsets(
    mark_tag: str,
    c1_pts: list[tuple[float, float]],
    c1_bbox: tuple[int, int, int, int],
    c1_aw: int,
    c2_bbox: tuple[int, int, int, int],
    c2_aw: int,
) -> tuple[int, int, int, int, int]:
    """Return `(dx1, dy1, dx2, dy2, advance_width)` in 4096 UPEM.

    Designed for zero diacritic overlap with clean visual separation across
    weights 300..700.
    """
    x0_1, y0_1, x1_1, y1_1 = c1_bbox
    x0_2, y0_2, x1_2, y1_2 = c2_bbox
    dx1 = 0
    dy1 = 0

    if mark_tag in ("u0300", "u0301"):
        # Latin/IPA combining grave/acute: center over base bbox, lift clearly above yMax.
        cx1 = 0.5 * (x0_1 + x1_1)
        cx2 = 0.5 * (x0_2 + x1_2)
        dx2 = round(cx1 - cx2)
        target_y0 = max(y1_1 + 260, y0_2)
        dy2 = round(target_y0 - y0_2)
        return dx1, dy1, dx2, dy2, c1_aw

    if mark_tag in ("u02e5", "u02e9"):
        # Tone-bar ligatures (U+100233, U+100234): place side by side in 4096 EM.
        dx2 = 2048
        dy2 = 0
        return dx1, dy1, dx2, dy2, 4096

    # Kana / hentaigana dakuten (u3099) & handakuten (u309a) in 4096 EM box.
    # Gothic's u3099/u309a are zero-width negative-X marks; normalize into [0, 4096].
    dx_base = 4096 if x1_2 < 500 else 0
    # Slightly tighten vertical position if needed to stay near standard dakuten height.
    dx2 = dx_base
    dy2 = 0
    if y1_2 > 3650:
        dy2 = 3650 - y1_2

    # Check clearance against c1 points in the upper band occupied by the mark.
    m_x0 = x0_2 + dx2
    m_x1 = x1_2 + dx2
    m_y0 = y0_2 + dy2
    band_pts = [x for (x, y) in c1_pts if y >= m_y0 - 220]
    min_gap = 190
    if band_pts:
        c1_upper_max = max(band_pts)
        # Allow a tiny right shift of mark up to xMax <= 4060 first, then gentle left shift of base.
        overlap = (c1_upper_max + min_gap) - m_x0
        if overlap > 0:
            right_room = max(0, 4060 - m_x1)
            shift_r = min(overlap, right_room)
            dx2 += shift_r
            rem = overlap - shift_r
            if rem > 0:
                left_room = max(0, x0_1 - 80)
                shift_l = min(rem, left_room)
                dx1 -= shift_l
                # If still tight on an unusually wide base, gently nudge base left to preserve gap.
                if rem > shift_l:
                    extra = min(rem - shift_l, 180)
                    dx1 -= extra
    # Ensure mark stays inside [0, 4096] horizontally when possible.
    if x1_2 + dx2 > 4096:
        dx2 = 4096 - x1_2
    # Guarantee advance covers composed ink for safety (kana/hentaigana target 4096).
    aw = 4096
    return dx1, dy1, dx2, dy2, aw


def _make_simple_glyph(
    coords1,
    end_pts1,
    flags1,
    dx1,
    dy1,
    coords2,
    end_pts2,
    flags2,
    dx2,
    dy2,
    sx1: float = 1.0,
    anchor_x1: float = 0.0,
):
    from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates

    n1 = len(coords1)
    if sx1 == 1.0:
        pts1 = [(x + dx1, y + dy1) for x, y in coords1]
    else:
        pts1 = [
            (round(anchor_x1 + (x - anchor_x1) * sx1) + dx1, y + dy1)
            for x, y in coords1
        ]
    pts2 = [(x + dx2, y + dy2) for x, y in coords2]
    shifted = pts1 + pts2
    all_end = list(end_pts1) + [ep + n1 for ep in end_pts2]
    all_flags = list(flags1) + list(flags2)

    g = Glyph()
    g.numberOfContours = len(all_end)
    g.coordinates = GlyphCoordinates(shifted)
    g.endPtsOfContours = all_end
    g.flags = bytearray(all_flags)
    g.program = __import__("fontTools.ttLib.tables.ttProgram", fromlist=["Program"]).Program()
    g.program.fromBytecode(b"")
    g.recalcBounds(None)
    return g


def _min_point_distance(p1: list[tuple[float, float]], p2: list[tuple[float, float]]) -> float:
    return min((x1 - x2) ** 2 + (y1 - y2) ** 2 for (x1, y1) in p1 for (x2, y2) in p2) ** 0.5


def _refine_kana_clearance_at_bold(
    c1_pts: list[tuple[float, float]],
    c1_deltas_700: list[tuple[float, float]],
    c2_pts: list[tuple[float, float]],
    c2_deltas_700: list[tuple[float, float]],
    dx1: int,
    dy1: int,
    dx2: int,
    dy2: int,
    anchor_x1: float,
    min_dist_target: float = 130.0,
) -> tuple[int, int, int, int, float, float]:
    """Ensure minimum wght=700 point-to-point separation between kana/hentaigana base and mark."""
    b1_700 = [(x + d[0], y + d[1]) for (x, y), d in zip(c1_pts, c1_deltas_700)]
    b2_700 = [(x + d[0], y + d[1]) for (x, y), d in zip(c2_pts, c2_deltas_700)]

    def eval_dist(tx1: int, ty1: int, tx2: int, ty2: int, sx: float) -> float:
        p1 = [
            (anchor_x1 + (x - anchor_x1) * sx + tx1, y + ty1)
            for x, y in b1_700
        ]
        p2 = [(x + tx2, y + ty2) for x, y in b2_700]
        return _min_point_distance(p1, p2)

    sx1 = 1.0
    dist = eval_dist(dx1, dy1, dx2, dy2, sx1)
    if dist >= min_dist_target:
        return dx1, dy1, dx2, dy2, sx1, dist

    # 1. Shift mark right (up to xMax2_700 <= 4060) and slightly up (up to +120, yMax2_700 <= 3780).
    x1_2_700 = max(x for x, _ in b2_700)
    y1_2_700 = max(y for _, y in b2_700)
    max_dx2 = max(dx2, int(4060 - x1_2_700))
    max_dy2 = min(dy2 + 120, int(3780 - y1_2_700))
    max_dy2 = max(dy2, max_dy2)
    step_dx2 = dx2
    while step_dx2 < max_dx2 and dist < min_dist_target:
        step_dx2 = min(max_dx2, step_dx2 + 40)
        dist = eval_dist(dx1, dy1, step_dx2, dy2, sx1)
    dx2 = step_dx2
    step_dy2 = dy2
    while step_dy2 < max_dy2 and dist < min_dist_target:
        step_dy2 = min(max_dy2, step_dy2 + 30)
        dist = eval_dist(dx1, dy1, dx2, step_dy2, sx1)
    dy2 = step_dy2
    if dist >= min_dist_target:
        return dx1, dy1, dx2, dy2, sx1, dist

    # 2. Shift base left (down to xMin1_700 >= 80).
    x0_1_700 = min(x for x, _ in b1_700)
    min_dx1 = min(dx1, int(80 - x0_1_700))
    step_dx1 = dx1
    while step_dx1 > min_dx1 and dist < min_dist_target:
        step_dx1 = max(min_dx1, step_dx1 - 40)
        dist = eval_dist(step_dx1, dy1, dx2, dy2, sx1)
    dx1 = step_dx1
    if dist >= min_dist_target:
        return dx1, dy1, dx2, dy2, sx1, dist

    # 3. Gentle horizontal compression of base anchored at its left edge.
    for cand in (0.97, 0.94, 0.91, 0.88, 0.85, 0.82):
        d = eval_dist(dx1, dy1, dx2, dy2, cand)
        sx1 = cand
        dist = d
        if dist >= min_dist_target:
            break
    return dx1, dy1, dx2, dy2, sx1, dist


def transform_kage_gj_face(source: Path, edition: Edition, pup: dict, dest: Path) -> dict:
    """Append 202 native 4096-UPEM variable combining PUP glyphs to KAGE GJ Face 1,
    composed strictly from KAGE MJ Face 0's own OFL glyf + gvar tables."""
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    with (
        TTFont(source, fontNumber=0, lazy=False) as f0,
        TTFont(source, fontNumber=1, lazy=False, recalcTimestamp=False, recalcBBoxes=False) as f1,
    ):
        require(f0["head"].unitsPerEm == 4096 and f1["head"].unitsPerEm == 4096, "expected 4096 UPEM")
        cm0 = f0.getBestCmap()
        glyf0 = f0["glyf"]
        gvar0 = f0["gvar"]
        hmtx0 = f0["hmtx"].metrics
        vmtx0 = f0["vmtx"].metrics

        glyf1 = f1["glyf"]
        gvar1 = f1["gvar"]
        hmtx1 = f1["hmtx"].metrics
        vmtx1 = f1["vmtx"].metrics
        ascender = f1["hhea"].ascent

        old_order = list(f1.getGlyphOrder())
        new_order = list(old_order)
        existing_names = set(old_order)
        old_cmap = f1["cmap"].getBestCmap()

        delta_cache: dict[str, dict[tuple, list[tuple[float, float]]]] = {}

        def get_deltas(gname: str) -> dict[tuple, list[tuple[float, float]]]:
            if gname not in delta_cache:
                delta_cache[gname] = _expand_glyph_variation_deltas(glyf0, gvar0, gname)
            return delta_cache[gname]

        new_cmap_updates: dict[int, str] = {}
        max_pts = f1["maxp"].maxPoints
        max_contours = f1["maxp"].maxContours
        stats: dict[str, int] = {"added": 0, "minGapTight": 0}
        tightest: list[tuple[int, str, str]] = []

        # Collect existing metrics explicitly before appending so expansion doesn't clobber them.
        new_hmtx = dict(hmtx1)
        new_vmtx = dict(vmtx1)

        for entry in pup["combining_pup"]:
            p_cp = parse_cp(entry["pup"])
            require(p_cp not in old_cmap, f"GJ combining_pup collision U+{p_cp:06X}")
            c1_cp = parse_cp(entry["ucs1"])
            c2_cp = parse_cp(entry["ucs2"])
            g1_name = cm0[c1_cp]
            g2_name = cm0[c2_cp]
            mark_tag = entry["kage_name"].split("-")[-1]

            gl1 = glyf0[g1_name]
            gl2 = glyf0[g2_name]
            require(not gl1.isComposite() and not gl2.isComposite(), f"composite source {g1_name}/{g2_name}")
            c1_coords, c1_ends, c1_flags = gl1.getCoordinates(glyf0)
            c2_coords, c2_ends, c2_flags = gl2.getCoordinates(glyf0)
            gl1.recalcBounds(glyf0)
            gl2.recalcBounds(glyf0)

            aw1, _lsb1 = hmtx0[g1_name]
            aw2, _lsb2 = hmtx0[g2_name]
            c1_pts = [(float(x), float(y)) for x, y in c1_coords]
            c2_pts = [(float(x), float(y)) for x, y in c2_coords]
            dx1, dy1, dx2, dy2, aw = compute_component_offsets(
                mark_tag,
                c1_pts,
                (gl1.xMin, gl1.yMin, gl1.xMax, gl1.yMax),
                aw1,
                (gl2.xMin, gl2.yMin, gl2.xMax, gl2.yMax),
                aw2,
            )

            d1_map = get_deltas(g1_name)
            d2_map = get_deltas(g2_name)
            sx1 = 1.0
            anchor_x1 = float(gl1.xMin)

            # Enforce wght=700 point-to-point separation on kana/hentaigana marks.
            if mark_tag in ("u3099", "u309a"):
                peak_key = (("wght", (0.0, 1.0, 1.0)),)
                d1_700 = d1_map.get(peak_key, [(0.0, 0.0)] * len(c1_pts))
                d2_700 = d2_map.get(peak_key, [(0.0, 0.0)] * len(c2_pts))
                dx1, dy1, dx2, dy2, sx1, min_d = _refine_kana_clearance_at_bold(
                    c1_pts, d1_700, c2_pts, d2_700, dx1, dy1, dx2, dy2, anchor_x1
                )
                tightest.append((round(min_d, 1), entry["pup"], entry["kage_name"], sx1))
                if min_d < 130.0:
                    stats["minGapTight"] += 1

            new_name = f"u{p_cp:06X}"
            require(new_name not in existing_names, f"duplicate glyph name {new_name}")
            existing_names.add(new_name)
            new_order.append(new_name)

            composed = _make_simple_glyph(
                c1_coords, c1_ends, c1_flags, dx1, dy1,
                c2_coords, c2_ends, c2_flags, dx2, dy2,
                sx1=sx1,
                anchor_x1=anchor_x1,
            )
            glyf1.glyphs[new_name] = composed
            max_pts = max(max_pts, len(composed.coordinates))
            max_contours = max(max_contours, composed.numberOfContours)

            # Compose full per-point gvar deltas with zero IUP bleed across c1/c2.
            n1 = len(c1_coords)
            n2 = len(c2_coords)
            zero1 = [(0, 0)] * n1
            zero2 = [(0, 0)] * n2
            all_axes = sorted(set(d1_map.keys()) | set(d2_map.keys()))
            tvs = []
            for axes_key in all_axes:
                d1 = [
                    (int(round(dx * sx1)), int(round(dy)))
                    for dx, dy in d1_map.get(axes_key, zero1)
                ]
                d2 = [(int(round(dx)), int(round(dy))) for dx, dy in d2_map.get(axes_key, zero2)]
                combined = d1 + d2 + [(0, 0), (0, 0), (0, 0), (0, 0)]
                axes_dict = {tag: vals for tag, vals in axes_key}
                tvs.append(TupleVariation(axes_dict, combined))
            gvar1.variations[new_name] = tvs

            lsb = int(composed.xMin)
            tsb = int(ascender - composed.yMax)
            new_hmtx[new_name] = (int(aw), lsb)
            new_vmtx[new_name] = (4096, tsb)
            new_cmap_updates[p_cp] = new_name
            stats["added"] += 1

        f1.setGlyphOrder(new_order)
        glyf1.glyphOrder = new_order
        f1["hmtx"].metrics = new_hmtx
        f1["vmtx"].metrics = new_vmtx
        f1["hhea"].numberOfHMetrics = len(new_order)
        f1["vhea"].numberOfVMetrics = len(new_order)
        f1["maxp"].numGlyphs = len(new_order)
        f1["maxp"].maxPoints = max_pts
        f1["maxp"].maxContours = max_contours
        gvar1.glyphCount = len(new_order)

        # Update Format 12 cmap (and any other full-Unicode subtable).
        for sub in f1["cmap"].tables:
            if sub.format == 12:
                sub.cmap.update(new_cmap_updates)

        os2 = f1["OS/2"]
        os2.ulUnicodeRange3 |= 1 << 26
        os2.usLastCharIndex = 0xFFFF

        bump_version_names(f1)

        # Recompile glyf/loca together with modified metrics, gvar, cmap, OS/2, name, head.
        # Leave fvar, avar, STAT, post byte-for-byte untouched.
        dirty = {
            "glyf", "loca", "gvar", "hmtx", "hhea", "vmtx", "vhea",
            "maxp", "cmap", "OS/2", "name", "head",
        }
        # Ensure head bboxes are refreshed cleanly.
        f1["head"].recalcBBoxes = True
        with dest.open("w+b") as stream:
            from fontTools.ttLib.sfnt import SFNTWriter

            # Compile dependent tables in strict fontTools order:
            # glyf -> loca, hmtx -> hhea, vmtx -> vhea, and head last.
            compiled: dict[str, bytes] = {}
            compiled["glyf"] = f1["glyf"].compile(f1)
            compiled["loca"] = f1["loca"].compile(f1)
            compiled["hmtx"] = f1["hmtx"].compile(f1)
            compiled["vmtx"] = f1["vmtx"].compile(f1)
            compiled["hhea"] = f1["hhea"].compile(f1)
            compiled["vhea"] = f1["vhea"].compile(f1)
            for tag in sorted(dirty - {"glyf", "loca", "hmtx", "vmtx", "hhea", "vhea", "head"}):
                compiled[tag] = f1[tag].compile(f1)
            compiled["head"] = f1["head"].compile(f1)

            writer = SFNTWriter(stream, len(f1.reader.tables), f1.sfntVersion)
            for tag in f1.reader.tables:
                writer[tag] = compiled[tag] if tag in dirty else f1.reader[tag]
            writer.close()

        tightest.sort()
        stats["tightest5"] = tightest[:5]
        return stats


def build_edition(source: Path, out_dir: Path, edition: Edition, overrides: dict, pup: dict) -> dict:
    require(digest(source) == edition.source_sha, f"wrong source SHA-256 for {source}")
    out_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out_dir) as staging:
        folder = Path(staging)
        face_paths = [folder / f"{g}.ttf" for g in edition.groups]
        mj_stats = transform_mj_face(source, edition, overrides, pup, face_paths[0])
        if edition.is_duo:
            copy_version_only_face(source, 1, face_paths[1])
            gj_stats = {"added": 0}
        else:
            gj_stats = transform_kage_gj_face(source, edition, pup, face_paths[1])
            copy_version_only_face(source, 2, face_paths[2])
        target = folder / edition.filename
        combine(face_paths, target)
        size = target.stat().st_size
        require(size <= MAX_OTC_BYTES, f"{edition.filename} exceeds 128 MB: {size}")
        install(target, out_dir / target.name)
        return {
            "name": target.name,
            "sha256": digest(out_dir / target.name),
            "bytes": size,
            "mj": mj_stats,
            "gj": gj_stats,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path, help="directory containing the four v0.13.0 OTCs")
    parser.add_argument("output", type=Path, help="output directory for v0.14.0 OTCs")
    parser.add_argument("--overrides", type=Path, default=DEFAULT_OVERRIDES_PATH)
    parser.add_argument("--pup", type=Path, default=DEFAULT_PUP_PATH)
    args = parser.parse_args()

    overrides, pup = load_tables(args.overrides, args.pup)
    for edition in EDITIONS:
        src = args.originals / edition.filename
        res = build_edition(src, args.output, edition, overrides, pup)
        print(
            f"{res['name']}: {res['bytes']:,} bytes sha256={res['sha256']} "
            f"mj={res['mj']} gj={res['gj']}",
            flush=True,
        )


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Emit data/jisx0213-default-overrides.json from visually audited JIS X 0213 candidates.

Clean non-CC-BY-SA derivation only (no mji.00602.xlsx):
  - JIS X 0213:2004 (euc_jis_2004)
  - IPAmjMincho 006.01 (IPA Font License v1.0)
  - IPAexMincho 004.01 (IPA Font License v1.0)
  - Noto Serif CJK JP Regular (SIL OFL 1.1)
  - BIZ UD Mincho Regular (SIL OFL 1.1)
  - GlyphWiki dump_newest_only.txt (GlyphWiki License)
  - Unicode IVD 2026-08-03 (Unicode License V3)

Visual audit contact sheets reviewed: /tmp/jisx0213-audit/sheet_01..06.png,
zoom_check.png, final11.png.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from fontTools.ttLib import TTFont

LAB = Path(__file__).resolve().parent / "glyph_lab"
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from duo_ivs import EXPECTED as DUO_EXTRA_IVS

IPAMJ = Path("work/type-lab/sources/ipamj-reference-font/ipamjm.ttf")
IVD = Path("work/issue-133/switch/pan/evidence/IVD_Sequences.txt")
CANDIDATES = Path("/tmp/jisx0213-audit/candidates.json")
OUT = Path("data/jisx0213-default-overrides.json")

# Visually verified KEEP items (where current IPAmj default already matches EX04/NT04/BZ04)
KEEP_DEFAULT = {
    "U+6062",  # 恢: mj011537 (HG1608) matches NT04/EX04 火 width & balance
    "U+6357",  # 捗: mj012413 already exact 1.00 match with EX04/NT04/BZ04
    "U+4C17",  # 䰗: mj005902 already exact 1.00 match with EX04/NT04/BZ04
    "U+5275",  # 創: mj007577 already exact 1.00 match with EX04/NT04/BZ04
    "U+5307",  # 匇: mj007762 matches EX04 (0.97 vs 0.90)
    "U+59FF",  # 姿: mj009691 already exact 1.00 match with EX04/NT04/BZ04
    "U+5B64",  # 孤: mj010073 already exact 1.00 match with EX04/NT04/BZ04
    "U+608B",  # 悋: mj011580 matches EX04 (0.97 vs 0.90)
    "U+615D",  # 慝: mj011831 already exact 1.00 match with EX04/NT04/BZ04
    "U+61B2",  # 憲: mj011949 already exact 1.00 match with EX04/NT04/BZ04
    "U+66B1",  # 暱: mj013387 already exact 1.00 match with EX04/NT04/BZ04
    "U+6A59",  # 橙: mj014512 already exact 1.00 match with EX04/NT04/BZ04
    "U+6B21",  # 次: mj014749 already exact 1.00 match with EX04/NT04/BZ04
    "U+7232",  # 爲: mj016743 already exact 1.00 match with EX04/NT04/BZ04
    "U+74E0",  # 瓠: mj017529 already exact 1.00 match with EX04/NT04/BZ04
    "U+76F4",  # 直: mj018123 already exact 1.00 match with EX04/NT04/BZ04
    "U+79A9",  # 禩: mj018952 already exact 1.00 match with EX04/NT04/BZ04
    "U+8EC0",  # 軀: mj025531 already exact 1.00 match with EX04/NT04/BZ04
    "U+914D",  # 配: mj026439 already exact 1.00 match with EX04/NT04/BZ04
    "U+9351",  # 鍑: mj027028 already exact 1.00 match with EX04/NT04/BZ04
}

# Explicit visual-audit overrides (codepoint -> target post_name for JIS X 0213:2004 default)
EXPLICIT_DEFAULT_TARGET = {
    "U+5DCD": "mj010742",  # 巍: 1.00 exact match (Cand2)
    "U+651D": "mj012921",  # 攝: aj1-13544 (0.8933 EX, 0.5551 NT)
    "U+7511": "mj017601",  # 甑: HG1644 (0.8884 EX vs 0.3966 DEF)
    "U+5F98": "mj011316",  # 徘: u5f98-j (0.9929 EX)
    "U+6756": "mj013620",  # 杖: u6756-j (0.9943 EX)
    "U+696F": "mj014230",  # 楯: koseki-1712 (vs j90-3d5d DEF)
    "U+7AC8": "mj019305",  # 竈: u7ac8-j (0.9930 EX)
    "U+7BDD": "mj019610",  # 篝: u7bdd / HG1626 (vs u7bdd-g / JA6832 DEF)
    "U+8654": "mj023286",  # 虔: u8654-jn (0.9932 EX)
    "U+8AB9": "mj024551",  # 誹: u8ab9 (vs j90-4870 DEF)
    "U+9137": "mj026413",  # 鄷: u9137-jn (0.9905 EX)
    "U+9477": "mj027375",  # 鑷: j83-6f52 (0.8876 EX)
    "U+9594": "mj027433",  # 閔: u9594-jn (0.9946 EX)
    "U+26FF8": "mj047097", # 𦿸: u26ff8-ue0101 (0.9398 EX, 0.6444 NT)
}

# Explicit visual-audit jp90 targets (codepoint -> JIS X 0208:1990 post_name)
EXPLICIT_JP90_TARGET = {
    "U+5F98": "mj011315",  # 徘: jp90 -> u5f98-jn
    "U+6062": "mj011538",  # 恢: jp90 -> JA1890
    "U+6756": "mj013622",  # 杖: jp90 -> u6756-k
    "U+696F": "mj014231",  # 楯: jp90 -> j90-3d5d
    "U+7511": "mj017599",  # 甑: jp90 -> JA2589
    "U+7AC8": "mj019304",  # 竈: jp90 -> u7ac8-ue0100
    "U+7BDD": "mj019611",  # 篝: jp90 -> JA6832
    "U+8654": "mj023285",  # 虔: jp90 -> u8654-ue0100
    "U+8AB9": "mj024550",  # 誹: jp90 -> j90-4870
    "U+53C9": "mj007988",  # 叉: jp90 -> u53c9-ue0100
    "U+5EFB": "mj011114",  # 廻: jp90 -> u5efb-k
    "U+6357": "mj012414",  # 捗: jp90 -> mj012414
    "U+7C82": "mj019811",  # 粂: jp90 -> u7c82-ue0102
}


def load_ivd_labels(path: Path) -> dict[tuple[int, int], list[str]]:
    out = defaultdict(list)
    with path.open(encoding="utf-8") as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if not s:
                continue
            seq, col, cid = [x.strip() for x in s.split(";")]
            b, vs = [int(x, 16) for x in seq.split()]
            out[(b, vs)].append(f"{col}:{cid}")
    return out


def main():
    data = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    ivd_labels = load_ivd_labels(IVD)
    mj_f = TTFont(IPAMJ, lazy=True)
    mj_cm = mj_f.getBestCmap()
    mj_uvs = next(t for t in mj_f["cmap"].tables if t.format == 14)

    cp_gn_vs = defaultdict(lambda: defaultdict(list))
    for vs, pairs in mj_uvs.uvsDict.items():
        for cp, gn in pairs:
            actual = mj_cm[cp] if gn is None else gn
            cp_gn_vs[cp][actual].append(vs)
    for (cp, vs), mj_name in DUO_EXTRA_IVS.items():
        gn = mj_name.lower()
        if vs not in cp_gn_vs[cp][gn]:
            cp_gn_vs[cp][gn].append(vs)

    def pick_vs(cp: int, gn: str) -> str:
        vs_list = cp_gn_vs[cp].get(gn, [])
        if not vs_list:
            raise ValueError(f"U+{cp:04X} glyph {gn} has NO IVS selector in IPAmj!")
        mj_pref = [v for v in vs_list if any(l.startswith("Moji_Joho:") for l in ivd_labels.get((cp, v), []))]
        vs = min(mj_pref) if mj_pref else min(vs_list)
        return f"U+{cp:04X} U+{vs:04X}"

    default_overrides = []
    override_by_cp = {}

    for it in data["audit_items"]:
        cp_s = it["codepoint"]
        cp = int(cp_s[2:], 16)
        def_gn = it["default_post_name"]
        if cp_s in KEEP_DEFAULT:
            continue
        target_gn = EXPLICIT_DEFAULT_TARGET.get(cp_s) or it["recommended_post_name"]
        if not target_gn or target_gn == def_gn:
            continue
        from_ivs = pick_vs(cp, def_gn)
        to_ivs = pick_vs(cp, target_gn)
        cat = "jp90_to_jp04" if it["in_jp90"] else "jis2013_exemplary"
        rec = {
            "codepoint": cp_s,
            "char": it["char"],
            "jis_cell": it["jis_cell"],
            "jis_level": it["jis_level"],
            "from_post_name": def_gn,
            "from_ivs": from_ivs,
            "to_post_name": target_gn,
            "to_ivs": to_ivs,
            "category": cat,
        }
        default_overrides.append(rec)
        override_by_cp[cp_s] = rec

    default_overrides.sort(key=lambda r: int(r["codepoint"][2:], 16))

    # Build jp90_substitutions for ALL 160 JIS X 0208:1990 <-> JIS X 0213:2004 kanji
    jp90_subs = []
    for jr in data["jp90_records"]:
        cp_s = jr["codepoint"]
        cp = int(cp_s[2:], 16)
        if cp_s in override_by_cp:
            from_gn = override_by_cp[cp_s]["to_post_name"]
        else:
            from_gn = jr["default_post_name"]
        to_gn = EXPLICIT_JP90_TARGET.get(cp_s) or jr["rec90_post_name"]
        if to_gn == from_gn:
            # If fallback still equals from_gn, warn and skip
            print(f"WARNING: jp90 {cp_s} ({jr['char']}) has identical from==to ({from_gn}); skipping")
            continue
        jp90_subs.append(
            {
                "codepoint": cp_s,
                "char": jr["char"],
                "jis_cell": jr["jis_cell"],
                "from_post_name": from_gn,
                "from_ivs": pick_vs(cp, from_gn),
                "to_post_name": to_gn,
                "to_ivs": pick_vs(cp, to_gn),
            }
        )
    jp90_subs.sort(key=lambda r: int(r["codepoint"][2:], 16))

    # Sanity checks
    assert len({r["codepoint"] for r in default_overrides}) == len(default_overrides)
    assert len({r["codepoint"] for r in jp90_subs}) == len(jp90_subs)
    mj_f.close()

    doc = {
        "schema_version": 1,
        "policy": "JIS X 0213:2004 exemplary glyph priority (clean non-CC-BY-SA derivation)",
        "sources": [
            "JIS X 0213:2004 (Python euc_jis_2004 codec)",
            "IPAmjMincho 006.01 (IPA Font License v1.0)",
            "IPAexMincho 004.01 (IPA Font License v1.0)",
            "Noto Serif CJK JP Regular (SIL OFL 1.1)",
            "BIZ UD Mincho Regular (SIL OFL 1.1)",
            "GlyphWiki dump_newest_only.txt (GlyphWiki License)",
            "Unicode IVD 2026-08-03 (Unicode License V3)",
        ],
        "counts": {
            "default_overrides": len(default_overrides),
            "default_overrides_jp90": sum(1 for r in default_overrides if r["category"] == "jp90_to_jp04"),
            "default_overrides_non_jp90": sum(1 for r in default_overrides if r["category"] != "jp90_to_jp04"),
            "jp90_substitutions": len(jp90_subs),
        },
        "default_overrides": default_overrides,
        "jp90_substitutions": jp90_subs,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT}: {doc['counts']}")


if __name__ == "__main__":
    main()

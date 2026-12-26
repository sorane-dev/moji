#!/usr/bin/env python3
"""Import and validate backward-compatible PUP tables from ~/mjq/data/ into data/backward-compat-pup.json."""

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

from fontTools.ttLib import TTFont

LAB = Path(__file__).resolve().parent / "glyph_lab"
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from duo_ivs import EXPECTED as DUO_EXTRA_IVS

DEFAULT_MJ_PUP = Path.home() / "mjq/data/mj-pup.csv"
DEFAULT_COMB_PUP = Path.home() / "mjq/data/pup-combind.csv"
DEFAULT_IPAMJ = Path("work/type-lab/sources/ipamj-reference-font/ipamjm.ttf")
DEFAULT_ACGJM = Path("work/issue-133/switch/acgjm.ttf")
DEFAULT_IVD = Path("work/issue-133/switch/pan/evidence/IVD_Sequences.txt")
DEFAULT_GW = Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
DEFAULT_OUT = Path("data/backward-compat-pup.json")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_ivd_moji_joho(ivd_path: Path) -> dict[tuple[int, int], str]:
    out = {}
    with ivd_path.open(encoding="utf-8") as f:
        for line in f:
            s = line.split("#", 1)[0].strip()
            if not s:
                continue
            seq, col, cid = [x.strip() for x in s.split(";")]
            if col == "Moji_Joho":
                b, vs = [int(x, 16) for x in seq.split()]
                out[(b, vs)] = cid
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mj-pup", type=Path, default=DEFAULT_MJ_PUP)
    p.add_argument("--comb-pup", type=Path, default=DEFAULT_COMB_PUP)
    p.add_argument("--ipamj", type=Path, default=DEFAULT_IPAMJ)
    p.add_argument("--acgjm", type=Path, default=DEFAULT_ACGJM)
    p.add_argument("--ivd", type=Path, default=DEFAULT_IVD)
    p.add_argument("--gw", type=Path, default=DEFAULT_GW)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = p.parse_args()

    # Load CSVs
    mj_rows = []
    with args.mj_pup.open(encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if not row or row[0].strip().startswith("MJ文字"):
                continue
            mj = row[0].strip()
            cp_s = row[1].strip()
            if not cp_s.startswith("U+"):
                raise ValueError(f"Unexpected PUP code format: {row}")
            cp = int(cp_s[2:], 16)
            if not (0x100000 <= cp <= 0x10FFFD):
                raise ValueError(f"PUP code outside Plane-16 PUA: {row}")
            mj_rows.append((mj, cp))

    comb_rows = []
    with args.comb_pup.open(encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if not row or row[0].strip().startswith("UCS"):
                continue
            c1 = int(row[0].strip()[2:], 16)
            c2 = int(row[1].strip()[2:], 16)
            pup = int(row[2].strip()[2:], 16)
            if not (0x100000 <= pup <= 0x10FFFD):
                raise ValueError(f"Combining PUP outside Plane-16 PUA: {row}")
            comb_rows.append((c1, c2, pup))

    # Validate uniqueness & no collisions with acgjm.ttf
    mj_cps = {cp for _, cp in mj_rows}
    comb_cps = {pup for _, _, pup in comb_rows}
    if len(mj_cps) != len(mj_rows) or len({m for m, _ in mj_rows}) != len(mj_rows):
        raise ValueError("Duplicate entry in mj-pup.csv")
    if len(comb_cps) != len(comb_rows) or len({(a, b) for a, b, _ in comb_rows}) != len(comb_rows):
        raise ValueError("Duplicate entry in pup-combind.csv")
    if mj_cps & comb_cps:
        raise ValueError(f"Collision between mj-pup and pup-combind: {mj_cps & comb_cps}")

    acgjm = TTFont(args.acgjm, lazy=True)
    ac_cps = set(acgjm.getBestCmap().keys())
    acgjm.close()
    if (mj_cps | comb_cps) & ac_cps:
        raise ValueError(f"Collision with acgjm.ttf: {(mj_cps | comb_cps) & ac_cps}")

    # Load IPAmj cmap, Format 14, and GSUB ccmp
    ipamj = TTFont(args.ipamj, lazy=True)
    ipamj_cmap = ipamj.getBestCmap()
    ipamj_order = set(ipamj.getGlyphOrder())
    ipamj_uvs = next(t for t in ipamj["cmap"].tables if t.format == 14)
    ipamj_hmtx = ipamj["hmtx"].metrics
    ipamj_upem = ipamj["head"].unitsPerEm
    ivd_mj = load_ivd_moji_joho(args.ivd)

    # Map MJ name -> base_cps & ivs_pairs
    mj_bases = defaultdict(list)
    mj_ivs = defaultdict(list)
    for cp, gn in ipamj_cmap.items():
        mj_bases[gn.upper()].append(cp)
    for vs, pairs in ipamj_uvs.uvsDict.items():
        for cp, gn in pairs:
            actual = ipamj_cmap[cp] if gn is None else gn
            mj_ivs[actual.upper()].append((cp, vs))
    for (cp, vs), mj_name in DUO_EXTRA_IVS.items():
        if (cp, vs) not in mj_ivs[mj_name.upper()]:
            mj_ivs[mj_name.upper()].append((cp, vs))

    # Resolve ccmp ligatures for pup-combind
    ccmp_ligs = {}
    gsub = ipamj["GSUB"].table
    lids = set()
    for fr in gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag == "ccmp":
            lids.update(fr.Feature.LookupListIndex)
    for lid in sorted(lids):
        for st in gsub.LookupList.Lookup[lid].SubTable:
            if hasattr(st, "ligatures"):
                for first, ligs in st.ligatures.items():
                    for lig in ligs:
                        if len(lig.Component) == 1:
                            ccmp_ligs[(first, lig.Component[0])] = lig.LigGlyph

    # Load GlyphWiki entries to confirm uXXXX-uYYYY exists for all 202 combining PUPs
    gw_names = set()
    with args.gw.open(encoding="utf-8") as f:
        for line in f:
            gw_names.add(line.split("|", 1)[0].strip())

    # Build mj_pup list (sorted by PUP codepoint)
    mj_pup_out = []
    for mj, cp in sorted(mj_rows, key=lambda x: x[1]):
        if mj.lower() not in ipamj_order:
            raise ValueError(f"{mj} missing from ipamjm.ttf")
        bases = sorted(mj_bases.get(mj, []))
        ivs_list = sorted(mj_ivs.get(mj, []))
        # Prefer registered Moji_Joho IVS, else any IVS, else bare base_cp
        mj_registered = [s for s in ivs_list if ivd_mj.get(s) == mj]
        chosen_ivs = mj_registered[0] if mj_registered else (ivs_list[0] if ivs_list else None)
        entry = {
            "mj": mj,
            "pup": f"U+{cp:06X}",
        }
        if chosen_ivs is not None:
            entry["ivs"] = f"U+{chosen_ivs[0]:04X} U+{chosen_ivs[1]:04X}"
        if bases:
            entry["base_cp"] = f"U+{bases[0]:04X}"
        if not chosen_ivs and not bases:
            raise ValueError(f"{mj} has neither IVS nor base codepoint in ipamjm.ttf!")
        mj_pup_out.append(entry)

    # Build combining_pup list (sorted by PUP codepoint)
    comb_pup_out = []
    for c1, c2, pup in sorted(comb_rows, key=lambda x: x[2]):
        g1 = ipamj_cmap.get(c1)
        g2 = ipamj_cmap.get(c2)
        if (g1, g2) not in ccmp_ligs:
            raise ValueError(f"Combining pair U+{c1:04X}+U+{c2:04X} not found in ipamjm.ttf ccmp")
        lig_gn = ccmp_ligs[(g1, g2)]
        kage_name = f"u{c1:04x}-u{c2:04x}"
        if kage_name not in gw_names:
            raise ValueError(f"GlyphWiki entry {kage_name} missing for U+{pup:06X}")
        adv = ipamj_hmtx[lig_gn][0]
        comb_pup_out.append(
            {
                "ucs1": f"U+{c1:04X}",
                "ucs2": f"U+{c2:04X}",
                "pup": f"U+{pup:06X}",
                "ipamj_post_name": lig_gn,
                "ipamj_advance_2048": int(round(adv * 2048 / ipamj_upem)),
                "kage_name": kage_name,
            }
        )

    ipamj.close()

    doc = {
        "schema_version": 1,
        "description": "Backward-compatible Plane-16 PUP mappings (後方互換PUP) for Bunsen Mincho & KAGE fonts",
        "sources": {
            "mj_pup": {
                "filename": args.mj_pup.name,
                "bytes": args.mj_pup.stat().st_size,
                "sha256": sha256_file(args.mj_pup),
                "count": len(mj_pup_out),
            },
            "combining_pup": {
                "filename": args.comb_pup.name,
                "bytes": args.comb_pup.stat().st_size,
                "sha256": sha256_file(args.comb_pup),
                "count": len(comb_pup_out),
            },
        },
        "mj_pup": mj_pup_out,
        "combining_pup": comb_pup_out,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}: mj_pup={len(mj_pup_out)}, combining_pup={len(comb_pup_out)}")
    print(f"  mj_pup range: {mj_pup_out[0]['pup']}..{mj_pup_out[-1]['pup']}")
    print(f"  combining_pup range: {comb_pup_out[0]['pup']}..{comb_pup_out[-1]['pup']}")
    half = sum(1 for r in comb_pup_out if r["ipamj_advance_2048"] < 1800)
    print(f"  combining_pup with advance < 1800/2048: {half}")


if __name__ == "__main__":
    main()

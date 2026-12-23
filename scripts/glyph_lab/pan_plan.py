"""Bind each new outline to a release glyph ID, including UVS and vertical alternates.

All font building is local. The source family name and licence are not inherited.
The MJ recovery edition is kept separate from the OFL release.
"""

import argparse
import csv
import json
import logging
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from fontTools.ttLib import TTFont

GROUPS = ("MJ", "GJ", "EX")
SIZES = (65471, 9422, 51002)
FILES = {
    "Mincho": (
        "base/BunsenMincho-PanCJK.otc",
        "935bddef01ba5ae65547372587735d44078e5cac901de7767985bdc168073378",
    ),
    "Gothic": (
        "pan/sources/BunsenGothic-PanCJK.otc",
        "fed3d9313572e29113de41dc1fda9416d9f2e40cf12126da3f1ba9429da614a8",
    ),
    "mj": ("pan/sources/ipamjm.ttf", "a3e84f495f3c388db7a1473bf1985c1c076d0c814100f10a027ca6853eb1e8cb"),
    "gj": ("acgjm.ttf", "8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85"),
}


def digest(p):
    h = sha256()
    with p.open("rb") as stream:
        while data := stream.read(1024 * 1024):
            h.update(data)
    return h.hexdigest()


def sources(root):
    return {k: root / p for k, (p, _) in FILES.items()}


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def store(p, doc):
    p.parent.mkdir(exist_ok=True, parents=True)
    tmp = p.with_suffix(p.suffix + ".new")
    tmp.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8"
    )
    tmp.replace(p)


def reach(f):
    mapping = {(cp,): f.getGlyphID(name) for cp, name in f.getBestCmap().items()}
    for t in f["cmap"].tables:
        if t.format == 14:
            for vs, pairs in t.uvsDict.items():
                for cp, g in pairs:
                    target = mapping[(cp,)] if g is None else f.getGlyphID(g)
                    if mapping.setdefault((cp, vs), target) != target or not target:
                        raise ValueError("malformed variation sequence")
    return mapping


def vertical(font):
    table = {}
    if "GSUB" not in font:
        return table
    gsub = font["GSUB"].table
    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag not in ("vert", "vrt2"):
            continue
        for i in record.Feature.LookupListIndex:
            for sub in gsub.LookupList.Lookup[i].SubTable:
                for first, last in sub.mapping.items():
                    table[font.getGlyphID(first)] = font.getGlyphID(last)
    return table


def prepare(root):
    paths = sources(root)
    if not paths["Gothic"].exists():
        paths["Gothic"].parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(root / "source/BunsenGothic-PanCJK-OTC-v0.9.0.zip") as z:
            (name,) = [n for n in z.namelist() if Path(n).name == paths["Gothic"].name]
            paths["Gothic"].write_bytes(z.read(name))
    if not paths["mj"].exists():
        with ZipFile(root / "originals/ipamj-reference-font/ipamjm00601.zip") as z:
            for name in ("ipamjm.ttf", "IPA_Font_License_Agreement_v1.0.txt", "Readme.txt"):
                (paths["mj"].parent / name).write_bytes(z.read(name))
    for k, file in paths.items():
        if digest(file) != FILES[k][1]:
            raise ValueError("unexpected source " + k)
    audit = defaultdict(dict)
    with (root / "audit/results.tsv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            audit[row["source"]][int(row["gid"])] = row["ref_name"]
    for i, name in enumerate(GROUPS):
        with (
            TTFont(paths["Mincho"], fontNumber=i, lazy=True) as release,
            TTFont(paths["Gothic"], fontNumber=i, lazy=True) as gothic,
        ):
            m = reach(release)
            vert = vertical(release)
            if (
                m != reach(gothic)
                or vert != vertical(gothic)
                or any(len(f.getGlyphOrder()) != SIZES[i] for f in (release, gothic))
            ):
                raise ValueError("repertoire differs by style")
            table = defaultdict(list)
            for seq, index in sorted(m.items()):
                table[index].append(list(seq))
            refs = {}
            if i < 2:
                key = name.lower()
                with TTFont(paths[key], lazy=True) as ref:
                    refmap = reach(ref)
                    source = ("IPAmj", "acgjm")[i]
                    for seq, gid in m.items():
                        if seq not in refmap:
                            continue
                        j = refmap[seq]
                        record = dict(
                            source=key, id=ref.getGlyphName(j).lower(), ref=j, audit=j in audit[source]
                        )
                        if refs.setdefault(gid, record) != record:
                            raise ValueError("ambiguous teacher")
                        if record["audit"] and audit[source][j] != record["id"]:
                            raise ValueError(f"mismatched teacher {j}")
                    if (
                        len(refs) != (60786, 9421)[i]
                        or len({r["ref"] for r in refs.values()}) != len(refs)
                        or {r["ref"] for r in refs.values() if r["audit"]} != set(audit[source])
                    ):
                        raise ValueError("incomplete teacher coverage")
            rows = []
            for gid in range(SIZES[i]):
                entry = refs.get(gid, dict(source="release", ref=gid, id=f"{name}-{gid:05}", audit=False))
                rows.append(dict(gid=gid, codes=table.get(gid, []), **entry))
            if set(range(1, SIZES[i])) != set(table).union(vert.values()):
                raise ValueError("unaccounted glyph")
            plan = dict(face=name, index=i, rows=rows, vertical=vert, files=FILES)
            print(name, len(rows), Counter((x["source"], x["audit"]) for x in rows), len(vert), flush=True)
            store(root / f"pan/plan-{name}.json", plan)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    prepare(parser.parse_args().root)

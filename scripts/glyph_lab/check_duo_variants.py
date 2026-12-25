"""Check independent MJ variant renderings directly from an extracted Duo ZIP."""

import argparse
import io
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import freetype as ft
from duo_ivs import extra
from duo_master import ARCHIVE, TOTAL
from fontTools.ttLib import TTFont
from pan_open_check import equivalent, signature
from pan_package import guard
from pan_plan import FILES, digest, reach, read, store
from pan_trace import mask


def groups_for(mapping):
    groups = defaultdict(set)
    for sequence, gid in mapping.items():
        groups[sequence[0]].add(gid)
    return {k: ids for k, ids in groups.items() if len(ids) > 1}


def inspect(directory):
    path = directory / "MJ/BunsenMinchoDuo-MJ-VF.otf"
    archive = directory / "MJ/Original/ipamjm00601.zip"
    doc = read(directory / "manifest.json")
    key = digest(path)
    guard(
        set(doc["faces"]) == {"MJ", "GJ"}
        and doc["faces"]["MJ"]["verification"]["variable"]["sha256"] == key,
        "expected the distributed Duo variable font",
    )
    guard(digest(archive) == ARCHIVE, "modified original archive")
    with ZipFile(archive) as z:
        (name,) = [n for n in z.namelist() if Path(n).name == "ipamjm.ttf"]
        data = z.read(name)
    guard(sha256(data).hexdigest() == FILES["mj"][1], "wrong original MJ")
    with TTFont(io.BytesIO(data), lazy=True) as src, TTFont(path, lazy=True) as vf:
        mapping = reach(vf)
        original = reach(src)
        additions = extra(src)
        guard(not original.keys() & additions.keys() and mapping == (original | additions), "cmap mismatch")
        names = src.getGlyphOrder()
        weights = [int(inst.coordinates["wght"]) for inst in vf["fvar"].instances]
        guard(
            len(names) == TOTAL == len(vf.getGlyphOrder()) and weights == [300, 400, 500, 600, 700],
            "incorrect coverage",
        )
    a, b = ft.Face(io.BytesIO(data)), ft.Face(str(path))
    groups = groups_for(mapping)
    gids = sorted(set().union(*groups.values()))
    guard(len(groups) == 5060 and len(gids) == 11391, "incomplete variant set")

    def labels(pairs):
        return [[names[i].upper(), names[j].upper()] for i, j in sorted(pairs)]

    measurements = []
    for size in (24, 128):
        before = equivalent(groups, {i: signature(mask(a, i, size)) for i in gids})
        for weight in weights:
            b.set_var_design_coords([weight])
            after = equivalent(groups, {i: signature(mask(b, i, size)) for i in gids})
            measurements.append(
                {
                    "pixels": size,
                    "weight": weight,
                    "same_in_original": labels(before),
                    "same_in_both": labels(before & after),
                    "newly_identical": labels(after - before),
                }
            )
            print(size, weight, "inherited", len(before & after), "new", len(after - before), flush=True)
    return {
        "font": key,
        "groups": len(groups),
        "glyphs": len(gids),
        "freetype": ft.version(),
        "measurements": measurements,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path, help="extracted BunsenMincho-Duo folder")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = inspect(args.directory)
    if args.output:
        store(args.output, result)
    guard(not any(row["newly_identical"] for row in result["measurements"]), "visually merged variants")

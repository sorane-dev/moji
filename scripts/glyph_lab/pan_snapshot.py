"""Compare the same KAGE routes against a second, separately pinned snapshot.

The release date in the archive manifest alone cannot identify its KAGE
definitions. Record both raw comparisons. Do not choose a different snapshot
per glyph, do not use IPAmj masks, and never generate a font from this audit.
"""

import argparse
import csv
from pathlib import Path

import freetype as ft
import numpy as np
from pan_direct import GID
from pan_expansion import SIZE, inputs, rank, render, siblings, statistics
from pan_plan import digest, read, store
from pan_trace import mask

FRESH = {
    "dump.tar.gz": "27ffaae93961ec44afece6ae65caeeff4ee6f6d286d4f7fe0d5d0c544e5e2b3a",
    "dump_newest_only.txt": "007669a2eaba905f87dabb64eb97ae5050fb4b701553647c1906c526e5a5e41d",
    "dump_all_versions.txt": "9ef7842fe915230348f3e9fa171fb233e7a78458ea5c32d9c00bb61402d7165e",
    "LICENSE.txt": "1435fc6023e5e48fbf3f98ceeb2b2401a11884bb2d9d9d964a13b539a2e249cc",
}


def compare(root):
    old, cfg, dump, rows, registered, regular, release = inputs(root, True)
    audit = read(old / "report.json")
    if (
        audit["config"] != digest(old / "inputs.json")
        or audit["overlaid"] != digest(old / "overlaid.json")
        or len(audit["rows"]) != len(cfg["gids"])
    ):
        raise ValueError("unverified first rendering")
    first, lost = render(old, cfg, dump, True)
    new = old.parent / "20261222"
    if any(digest(new / file) != s for file, s in FRESH.items()):
        raise ValueError("unrecognized second snapshot")
    other = dict(cfg, pins={**cfg["pins"], **{k: v for k, v in FRESH.items() if k in cfg["pins"]}})
    record = new / "inputs.json"
    if record.exists() and read(record) != other:
        raise ValueError("different glyph roster")
    store(record, other)
    second, missing = render(new, other, new / dump.name, True)
    if lost or missing:
        raise ValueError("incomplete replay")
    source = ft.Face(str(release), index=0)
    proof = ft.Face(str(regular))
    peers = siblings(rows)
    measured = []
    for k, baseline in enumerate(audit["rows"]):
        i = baseline["gid"]
        if i != cfg["gids"][k] or baseline["key"] != cfg["keys"][k]:
            raise ValueError("unexpected order")
        changed = not np.array_equal(first[k], second[k])
        match = baseline["expected"]
        earlier = baseline["previous"]
        if changed:
            tile = (second[k], 0, 0)
            if i != GID:
                match = rank(tile, mask(proof, i, SIZE), {x: mask(proof, x, SIZE) for x in peers[i]})
            earlier = rank(tile, mask(source, i, SIZE), {x: mask(source, x, SIZE) for x in peers[i]})
        measured.append(
            dict(
                gid=i,
                key=baseline["key"],
                ivd=i in registered,
                scalar=baseline["scalar"],
                changed=changed,
                expected=match,
                previous=earlier,
                first=baseline["expected"],
                parent=baseline["previous"],
            )
        )
    stats = {}
    for label, selected in (
        ("all", measured),
        ("ivd", [q for q in measured if q["ivd"]]),
        ("scalar", [q for q in measured if q["scalar"]]),
    ):
        result = statistics(selected)
        result.update(
            changed=sum(x["changed"] for x in selected),
            below90_first=sum(x["first"]["iou"] < 0.9 for x in selected),
            below90_both=sum(max(x["first"]["iou"], x["expected"]["iou"]) < 0.9 for x in selected),
            low_new=sum(x["expected"]["iou"] < 0.9 <= x["previous"]["iou"] for x in selected),
        )
        stats[label] = result
        print(label, result, flush=True)
    store(
        new / "report.json",
        dict(
            baseline=digest(old / "report.json"),
            images=digest(new / "overlaid.json"),
            stats=stats,
            pins=FRESH,
            rows=measured,
        ),
    )
    # Blank columns mean no sibling with the same base. Every row keeps the actual source route.
    with (new / "comparison.tsv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "GID",
                "identifier",
                "route",
                "IVD_Moji_Joho",
                "keys",
                "changed_render",
                "first_vs_release",
                "second_vs_release",
                "first_vs_proof",
                "second_vs_proof",
                "sibling_gid",
                "margin_to_sibling",
            ]
        )
        for r in measured:
            gid = r["gid"]
            route = r["key"]
            name = cfg["via_scalar"].get(str(gid), route)
            seqs = ";".join(" ".join(f"U+{v:04X}" for v in c) for c in rows[gid]["codes"])
            writer.writerow(
                [
                    gid,
                    "MJ" + name[4:],
                    route,
                    int(r["ivd"]),
                    seqs,
                    int(r["changed"]),
                    *(round(r[p]["iou"], 8) for p in ["parent", "previous", "first", "expected"]),
                    r["expected"].get("sibling", ""),
                    r["expected"].get("margin", ""),
                ]
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    compare(parser.parse_args().root)

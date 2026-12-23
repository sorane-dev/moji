"""Export portable, editable masters from the reviewed image reconstruction.

The compiler consumes just per-glyph cubic paths, three sets of wght deltas
and the non-outline OpenType tables. No reference font or training data is
needed to rebuild a source bundle. The two licenses use distinct trees.
"""

import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path

from pan_family import (
    attest,
    home,
    sources_for_face,
    validate_face,
)
from pan_font import records
from pan_package import guard
from pan_plan import GROUPS, digest, read, store
from pan_shapes import WIDTH

REGULAR = {
    ("Mincho", "MJ"): "ec4c04d967618ef7d8d561232d888708e79fcaed9720cd30de8b25c59ebd5bdf",
    ("Mincho", "GJ"): "e4e644e45191090c7e690348f0cfd168c36d9a488516a2dce36b8c0e879c413a",
    ("Mincho", "EX"): "3dd98c23d88433c242f1372926cef4540725d4290345b54eb3faf550d2f0739d",
    ("Gothic", "MJ"): "bb320a3593f2cf095e3c63c55b104dbbd18a6515e547be11463e7ca3cb09f717",
    ("Gothic", "GJ"): "adbc2a4d92387b0bf3341b77550b51207d1d0ec09758bc915fdb5eee7c58eddd",
    ("Gothic", "EX"): "cd05f62cc349c9e75768c5362dea8f774ee40087423f10e6837644a1de51206e",
}


def outline_check(row, changes):
    guard((row["kind"] == "space") == (not row["loops"]), "unexpected blank")
    guard(sum(tags.count(1) for tags, _ in row["loops"]) == len(changes), "misaligned vertex count")
    return {"gid": row["gid"], "loops": row["loops"], "moves": changes}


def dump_records(folder, stream, total):
    folder.mkdir(exist_ok=True, parents=True)
    blobs = {}
    block = []
    count = 0
    for item, delta in stream:
        guard(item["gid"] == count, "glyph out of order")
        block.append(outline_check(item, delta))
        count += 1
        if len(block) < WIDTH and count < total:
            continue
        name = f"{block[0]['gid']:05}.json.gz"
        data = json.dumps(block, separators=(",", ":"), allow_nan=False).encode()
        packed = gzip.compress(data, compresslevel=3, mtime=0)
        tmp = folder / (name + ".new")
        tmp.write_bytes(packed)
        tmp.replace(folder / name)
        blobs[name] = sha256(packed).hexdigest()
        block.clear()
        if count % (WIDTH * 32) == 0 or count == total:
            print(folder.parent.name, folder.name, count, flush=True)
    guard(count == total and not block, "truncated masters")
    store(folder / "index.json", {"count": count, "blocks": blobs})
    return digest(folder / "index.json")


def export_ofl(root, destination, style):
    folder = destination / style
    folder.mkdir(exist_ok=True, parents=True)
    terms, pins = attest(root, style)
    for name, data in terms.items():
        f = folder / name
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(data)
    report = read(root / "collections" / style / "collection.json")
    maps = ["face\tgid\tsequences\tvertical_for_gid\tgj_name\tsource\tkey_or_gid\n"]
    faces = {}
    for group in GROUPS:
        plan, info, roles, witness = validate_face(root, style, group)
        entry = report["evidence"][group]
        guard(
            entry["regular"] == witness["regular"] == REGULAR[style, group]
            and entry["input"] == witness["input"]
            and entry["positions"] == witness["positions"],
            "wrong static or variable master",
        )
        maps.extend(sources_for_face(root, style, group, plan, info, roles))
        data = records(home(root, style, group), style, group, info["count"], True, info["edits"])
        path = folder / group / "outlines"
        key = dump_records(path, data, info["count"])
        faces[group] = {"geometry": key, "source": entry}
    table = folder / "sources.tsv"
    table.write_bytes("".join(maps).encode())
    guard(digest(table) == report["mapping"], "source ledger changed")
    store(
        folder / "approval.json",
        {
            "style": style,
            "faces": faces,
            "inputs": pins,
            "mapping": report["mapping"],
            "licenses": {k: digest(folder / k) for k in terms},
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic"])
    export_ofl(**vars(p.parse_args()))

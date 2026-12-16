"""Offer variant spellings after the class reader has made a proposal.

Select a source-wide grammar before inspecting any test query. Include only
the 9,456 character stems already present in the training-only dictionary.
No full pair counts or target-root labels. Do not add any index vectors or
let the new entries increase a stem's vote in the original classifier.
"""

import argparse
import gzip
import json
import re
from hashlib import sha256
from pathlib import Path

import numpy as np
from sources import hash_of

from .library import symbol
from .pairs import bounds
from .transfer import check

# GlyphWiki regional forms and selector spellings, plus numbered alternates.
# The dump is the authority for the outline, the suffix alone is not.
SUFFIX = re.compile(
    r"(?:(?:g|j|k|kp|t|h|v|i|s|jn|jv|gv|kv|th|vv)(?:0[1-9]|1[0-2])?|u(?:e01[0-9a-e][0-9a-f]|fe0[0-9a-f])|(?:0[1-9]|1[0-2])(?:-(?:[gkjthv]|itaiji))?|itaiji|var|[gjkthv]-(?:0[1-9]|1[0-2]))(?:-(?:var-)?[0-9]{3})?"
)


def revisions(folder):
    names = set((folder / "join.txt").read_text().splitlines())
    allowed = [
        n
        for n in json.loads((folder / "all.json").read_bytes())
        if n.partition("@")[0] in names and n.partition("@")[2].isdigit()
    ]
    check(allowed, "no history")
    (folder / "versions.txt").write_text("\n".join(sorted(allowed)) + "\n")
    print(len(allowed), "referenced revisions")


def choose(dump, original, folder):
    known = set((original / "part-list.txt").read_text().splitlines())
    allowed = set(map(symbol, known))
    check(
        None not in allowed
        and hash_of(dump)
        == json.loads((original / "parts.json").read_bytes())["atlas"],
        "unexpected training library",
    )
    labels = []
    with dump.open() as f:
        for row in f:
            name = row.partition("|")[0].strip()
            if (
                name.startswith("u")
                and name not in known
                and symbol(name) in allowed
                and SUFFIX.fullmatch(name.partition("-")[2])
            ):
                labels.append(name)
    check(len(set(labels)) == len(labels), "ambiguous component")
    folder.mkdir(parents=True, exist_ok=True)
    names = folder / "more.txt"
    names.write_text("\n".join(sorted(labels)) + "\n")
    print(
        "stems",
        len(allowed),
        "read",
        len(known),
        "alternates",
        len(labels),
        "sha256",
        hash_of(names),
        flush=True,
    )


def expand(original, folder):
    """Add lookup-only drawings. Preserve all the trained search bytes."""
    meta = json.loads((original / "parts.json").read_bytes())
    data = original / "parts.gz"
    check(hash_of(data) == meta["compressedSha256"], "stale library")
    raw = gzip.decompress(data.read_bytes())
    check(sha256(raw).hexdigest() == meta["sha256"], "wrong search data")
    mark = b'{"definitions":'
    check(
        raw.startswith(b"MOJIDB10") and raw.count(mark) == 1, "unsupported reader data"
    )
    prefix, body = raw.split(mark)
    items = json.loads(mark + body)
    keys = {n for n, *_ in items["keys"]}
    labels = {symbol(n) for n in keys}
    all_parts = json.loads((folder / "all.json").read_bytes())
    check(
        len(all_parts) <= 120000
        and all(all_parts.get(k) == v for k, v in items["definitions"].items()),
        "changed old component",
    )
    extra = []
    empty = []
    for stem in ["more", "versions"]:
        src = folder / stem
        refs = (folder / (stem + ".txt")).read_text().splitlines()
        index = (src / "index.jsonl").read_text().splitlines()
        table = np.memmap(src / "masks.bin", dtype=np.uint8, mode="r").reshape(
            -1, 96, 96
        )
        for row, pic, ref in zip(index, table, refs, strict=True):
            name, strokes, _ = json.loads(row)
            check(
                name == ref
                and strokes > 0
                and name in all_parts
                and name not in keys
                and symbol(name) in labels,
                "invalid supplemental name",
            )
            box = bounds(pic)
            if min(box[2:]) == 0:
                empty.append(name)
                continue
            extra.append((name, box))
            keys.add(name)
    items["definitions"] = all_parts
    items["extras"] = sorted(extra)
    items["strict"] = True
    raw = (
        prefix
        + json.dumps(
            items, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    )
    check(len(raw) <= 48 * 1024**2, "too large for reader")
    dest = folder / "parts.gz"
    dest.write_bytes(gzip.compress(raw, compresslevel=7, mtime=0))
    n = sum("@" in key for key, _ in extra)
    summary = {
        **meta,
        "bytes": len(raw),
        "sha256": sha256(raw).hexdigest(),
        "compressed": dest.stat().st_size,
        "compressedSha256": hash_of(dest),
        "definitions": len(all_parts),
        "extras": len(extra),
        "regional": len(extra) - n,
        "revisions": n,
        "strict": True,
        "empty": empty,
        "base": meta["sha256"],
        "search": sha256(prefix).hexdigest(),
    }
    (folder / "parts.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False) + "\n"
    )
    print(json.dumps(summary, ensure_ascii=False)[:830], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dump", type=Path)
    p.add_argument("library", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--revisions", action="store_true")
    p.add_argument("--build", action="store_true")
    a = p.parse_args()
    if a.build:
        expand(a.library, a.out)
    elif a.revisions:
        revisions(a.out)
    else:
        choose(a.dump, a.library, a.out)

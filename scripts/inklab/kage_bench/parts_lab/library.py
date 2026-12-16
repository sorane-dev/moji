"""Choose candidates independently of any GJ number or its near match.

Only unversioned CJK roots and a small set of named variants are included.
The parser used for expansion is moji-kage-format. Rasterization and part
labels come from the repository's component-atlas command.
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
from sources import hash_of

from . import HOME

BASE = re.compile(r"u([0-9a-f]{4,6})(?:-(.*))?")
ROLES = re.compile(r"(?:0[1-9]|1[0-2])(?:-var-00[1-3]|-[jg])?")


def is_kanji(code):
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0x20000 <= code <= 0x2FA1F
        or 0x30000 <= code <= 0x3347F
    )


def symbol(key):
    name = key.split("@", 1)[0]
    m = BASE.fullmatch(name)
    if m and is_kanji(int(m[1], 16)):
        return chr(int(m[1], 16))
    return None


def choose(path):
    types = Counter()
    seen = set()
    with path.open() as f:
        for line in f:
            name = line.partition("|")[0].strip()
            m = BASE.fullmatch(name)
            if not m or not is_kanji(int(m[1], 16)):
                continue
            code = m[2] or ""
            if code not in ("", "j", "jn", "var-001") and not ROLES.fullmatch(code):
                continue
            if name in seen:
                raise ValueError("ambiguous root " + name)
            seen.add(name)
            types[code or "plain"] += 1
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "names.txt").write_text("".join(t + "\n" for t in sorted(seen)))
    record = {"hash": hash_of(path), "entries": len(seen), "forms": dict(types)}
    print(record["entries"], types.most_common(10))
    (HOME / "inputs.json").write_text(
        json.dumps(record, sort_keys=True, indent=1) + "\n"
    )


def atlas(folder=HOME / "source"):
    summary = json.loads((folder / "summary.json").read_bytes())
    index = [
        json.loads(row) for row in (folder / "index.jsonl").read_text().splitlines()
    ]
    n = summary["side"]

    def images(file, key):
        pixels = np.memmap(folder / file, mode="r", dtype=np.uint8)
        return pixels.reshape(summary[key], n, n)

    assert len(index) == summary["count"] and n == 96
    return index, images("masks.bin", "count"), images("parts.bin", "pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    choose(parser.parse_args().dump)

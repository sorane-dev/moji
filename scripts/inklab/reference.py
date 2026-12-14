"""Reference-only reconstruction test. Only this experiment reads GlyphWiki.

No query glyph, KAGE definition or comparison output is consumed by a generator.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from fontTools.ttLib import TTFont
import numpy as np
from sources import ROOT

MASKS = Path("target/release/examples/ink_masks")
AI = Path("target/release/moji-kage-ai")
RANGE = range(0x1B001, 0x1B11F)
DUMP = Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")


def input_rows(root, dump):
    folder = root / "fit"
    folder.mkdir(exist_ok=True, parents=True)
    rows = {}
    dig = hashlib.sha256()
    with dump.open("rb") as f:
        for line in f:
            dig.update(line)
            if not line.startswith((b" u1b0", b" u1b1")):
                continue
            k, _, q = map(str.strip, line.decode().split("|", 2))
            if len(k) == 6 and "u1b001" <= k <= "u1b11e":
                rows[k] = q
    ttf = TTFont(root / "sources/ipamj-reference-font/ipamjm.ttf")
    cmap = ttf.getBestCmap()
    result = []
    for cp in RANGE:
        k = f"u{cp:x}"
        raw = rows[k]
        deps = {a.split(":")[7] for a in raw.split("$") if a.startswith("99:")}
        assert all(not any(t.startswith("99:") for t in rows[dep].split("$")) for dep in deps)
        result.append(
            dict(
                cp=f"U+{cp:X}",
                gid=str(ttf.getGlyphID(cmap[cp])),
                kage=k,
                raw=raw,
                deps={d: rows[d] for d in sorted(deps)},
            )
        )
    (folder / "inputs.json").write_text(json.dumps(result))
    (folder / "dump.sha256").write_text(dig.hexdigest() + "\n")
    print(len(result), dig.hexdigest())


def font(root):
    return root / "sources/ipamj-reference-font/ipamjm00601.zip"


def run(root, threads):
    folder = root / "fit"
    args = [
        AI,
        "fit-cursive",
        "--input",
        folder / "inputs.json",
        "--ipamj",
        font(root),
        "--out-dir",
        folder,
    ]
    subprocess.run(args, check=True, env=dict(os.environ, RAYON_NUM_THREADS=str(threads)))


def raster(root, size, paths=None):
    if paths is None:
        args = ["ref", font(root)]
        n = len(RANGE)
    else:
        file = root / "fit" / f"paths-{os.getpid()}.json"
        file.write_text(json.dumps(paths))
        args = ["paths", file]
        n = len(paths)
    raw = subprocess.check_output([MASKS, *args, str(size)])
    if paths is not None:
        file.unlink()
    return np.frombuffer(raw, np.uint8).reshape(n, size, size)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["input", "run", "measure"])
    p.add_argument("--root", default=ROOT, type=Path)
    p.add_argument("--dump", default=DUMP, type=Path)
    p.add_argument("--threads", default=5, type=int)
    a = p.parse_args()
    if a.task == "input":
        input_rows(a.root, a.dump)
    elif a.task == "run":
        run(a.root, a.threads)
    else:
        from curves import measure_reference

        measure_reference(a.root)

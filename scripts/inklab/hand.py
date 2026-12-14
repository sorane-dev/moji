"""Anonymous pen traces from the public Handwritten Stroke LOD export.

Retain path, character and numeric capture reference for reproducibility.
Never store or train on timestamps, contributor attributes or evaluations.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import quote
import subprocess


from traces import ROOT, SPLITS, to_array

SOURCE = "https://strokelod.watneru.com/export"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
HIRAGANA = (
    "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
)
LIMIT = 462
SNAPSHOT = "59780a5eb75ce50345b9e162224bfac91ec100dc0f1b97c1fe970905ea0df494"


def download(folder, c):
    path = folder / f"{ord(c):05x}.json"
    if not path.is_file():
        url = SOURCE.replace("/export", "/api/export") + "?format=jsonld&character=" + quote(c)
        for j in range(3):
            time.sleep(0.95 + 2 * j)
            try:
                items = json.loads(
                    subprocess.check_output(
                        ["curl", "-fsS", "--max-time", "20", "--max-filesize", "2000000", url]
                    )
                )
                break
            except (OSError, subprocess.CalledProcessError):
                if j == 2:
                    raise
        part = {}
        for item in items:
            if item.get("license") != LICENSE or item["@type"] != "CaptureEvent":
                continue
            number = int(item["@id"].split("/capture/")[-1])
            if number > LIMIT:
                continue
            if int(item["character"].split("U+")[-1], 16) != ord(c):
                raise ValueError("unexpected character")
            strokes = []
            for s in sorted(item["strokes"], key=lambda q: q["order"]):
                if not re.fullmatch(r"M [0-9.]+ [0-9.]+( L [0-9.]+ [0-9.]+)*", s["path"]):
                    raise ValueError("expected a polyline")
                strokes.append(
                    [[float(x), float(y)] for x, y in re.findall(r"([0-9.]+) ([0-9.]+)", s["path"])]
                )
            part[number] = strokes
        path.write_text(json.dumps(part, sort_keys=True, separators=(",", ":")) + "\n")
    return json.loads(path.read_text())


def load(root, fetch=False):
    folder = root / "sources/lod/paths"
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    hash = sha256()
    for c in HIRAGANA:
        path = folder / f"{ord(c):05x}.json"
        if not path.is_file() and not fetch:
            raise ValueError("run hand.py --fetch first")
        part = download(folder, c)
        hash.update(path.name.encode() + path.read_bytes())
        if fetch:
            print(c, len(part), flush=True)
        split = next(k for k, v in SPLITS.items() if c in v)
        for k, strokes in part.items():
            if not strokes:
                continue
            # LOD places the largest dimension on 0..108. Leave ten units of
            # breathing space on each side. Do not use the target font to fit.
            q = to_array(strokes, 108) * 108 / 128 + 10
            items.append((int(k), c, q, split))
    assert len({r[0] for r in items}) == len(items)
    if hash.hexdigest() != SNAPSHOT:
        raise ValueError("the public LOD export has changed since capture 462")
    return sorted(items), hash.hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args()
    rows, sha = load(a.root, a.fetch)
    info = dict(
        source=SOURCE,
        license=LICENSE,
        through=LIMIT,
        paths_sha256=sha,
        characters=len({x[1] for x in rows}),
        n=len(rows),
        counts={k: sum(row[-1] == k for row in rows) for k in SPLITS},
    )
    (a.root / "sources/lod/index.json").write_text(json.dumps(info, indent=1) + "\n")
    print(info)

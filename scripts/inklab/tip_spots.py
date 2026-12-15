"""Build pointwise classification data on the same local reader as the UI.

The stored targets are the automatic stroke-role alignment from KanjiVG,
not labels made by expert readers. Only raw contour features enter the net.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import os
import subprocess

from sources import HERE, ROOT, fonts, hash_of
from tip_harvest import FAMILIES
from tip_dev import DEV
from tip_labels import LABELS


def run(a):
    base = a.root / "nibs"
    out = base / "spots"
    out.mkdir(parents=True, exist_ok=True)
    files = fonts(a.root)
    items = [(name, str(files[name]), name in DEV) for name in FAMILIES + DEV]
    inputs = out / "inputs.json"
    inputs.write_text(json.dumps(dict(letters=LABELS, fonts=items), ensure_ascii=False))
    if a.subset:
        items = items[: a.subset]
    procs = []
    for j in range(a.jobs):
        cmd = [a.node, str(HERE / "tip_spots.mjs"), str(out), str(j), str(a.jobs)]
        if a.subset:
            cmd.append(str(a.subset))
        procs.append(subprocess.Popen(cmd))
    rc = [p.wait() for p in procs]
    if any(rc):
        raise ValueError(rc)
    index(base, out, items, files)


def index(base, out, items, files):
    record = dict(
        reader=hash_of(base / "type/tip_face.wasm"),
        hints=hash_of(base / "hints.json"),
        data={n: hash_of(out / (n + ".f32")) for n, *_ in items},
        fonts={n: hash_of(files[n]) for n, *_ in items},
    )
    (out / "features.json").write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--node", default=os.environ.get("NODE", "node"))
    p.add_argument("--subset", type=int)
    run(p.parse_args())

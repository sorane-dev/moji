"""A weighted drawing table aligned by the same original-stump procedure.

Each training target is an observed print contour. The model sees only
source strokes, pen-hand features learned from the example text and
their paired practice cuts. No target is fed to the stroke renderer.
"""

import json
import subprocess
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sources import CHARS, HERE, ROOT, hash_of
from tip_exchange import DEV, FACES, KNOWN
from tip_panel import sans
from tip_practice_inputs import panel
from tip_press_data import probe


def render(root, node, sheet, j):
    name = FACES[j]
    folder = root / "nibs/edge/source"
    record = json.loads(sheet.read_text())[name]
    dest = folder / (name + ".json")
    if dest.exists():
        meta = json.loads(dest.read_text())
        if (
            meta["input"] == record["input"]
            and meta["script"] == record["worker"]
            and meta["card"] == record["card"]
            and meta["letters"] == record["letters"]
            and hash_of(dest.with_suffix(".jsonl")) == meta["sha"]
        ):
            return
        raise ValueError("old draft " + name)
    with dest.with_suffix(".log").open("w") as log:
        subprocess.run(
            [
                node,
                str(HERE / "tip_edge_sources.mjs"),
                str(root / "nibs"),
                str(sheet),
                name,
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    print(name, len(record["letters"]), flush=True)


def prepare(o):
    base = o.root / "nibs"
    folder = base / "edge/source"
    folder.mkdir(parents=True, exist_ok=True)
    trial = folder / "schedule.json"
    faces = {}
    input_stamp = hash_of(base / "press/input.json")
    worker = hash_of(base / "press/worker.js")
    names = [*DEV, *KNOWN]
    for name in names:
        j = FACES.index(name)
        letters = panel(o.root) + CHARS["val"]
        if name in KNOWN:
            letters += CHARS["train"]
        letters = "".join(dict.fromkeys(letters))
        card = probe(o.root, name, sans(j)).round(8).tolist()
        faces[name] = {
            "letters": letters,
            "card": card,
            "input": input_stamp,
            "worker": worker,
        }
    trial.write_text(json.dumps(faces, ensure_ascii=False))
    print(len(faces), sum(len(v["letters"]) for v in faces.values()), flush=True)
    with ThreadPoolExecutor(max_workers=o.jobs) as jobs:
        futures = [jobs.submit(render, o.root, o.node, trial, FACES.index(k)) for k in names]
        for f in futures:
            f.result()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--node", default="node")
    prepare(p.parse_args())

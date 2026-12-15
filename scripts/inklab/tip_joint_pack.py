"""Bundle learned inference weights and only the 32-letter demonstrations."""

from argparse import ArgumentParser
from pathlib import Path
from base64 import b64decode
import json, zlib
import numpy as np

from sources import ROOT, hash_of
from tip_edge_pack import pack
from tip_joint_record import record
from tip_joint_panel import study
from tip_practice_inputs import panel
from tip_web import brief


def library(root):
    path = root / "nibs/practice/sheet.json"
    data = json.loads(path.read_text())
    assert data["letters"] == panel(root)
    book = {}
    for name, archive in data["samples"].items():
        items = np.frombuffer(zlib.decompress(b64decode(archive)), dtype="<f4").reshape(-1, 50)
        key, labels = study(root, name)
        raw = np.c_[key["letter"], key["kind"], key["f"]].astype(np.float32)
        if not np.array_equal(items[:, :10], raw):
            raise ValueError("different practice rows " + name)
        book[name] = [round(float(v), 6) for row in labels for v in record(row)]
    return {"turns": book, "sheet": hash_of(path)}


def export(root, name="program"):
    base = root / "nibs"
    folder = base / "edge" / name
    meta = json.loads((folder / "run.json").read_text())
    reader = pack(folder.parent / meta["source"])
    assert reader["sha"] == meta["sha"]
    packet = {
        "revision": 1,
        "press": hash_of(base / "press/input.json"),
        "basis": hash_of(base / "matrix.json"),
        **reader,
        "script": pack(folder),
        **library(root),
    }
    file = folder / "pen.json"
    file.write_text(brief(packet))
    print(file.stat().st_size, len(zlib.compress(file.read_bytes())), hash_of(file))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--name", default="program")
    export(**vars(p.parse_args()))

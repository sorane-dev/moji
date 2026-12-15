"""Bring 16 local kanji and up to 16 practice kanji to the pen. No font file is sent or embedded.

Only share a saved reference pack if the design can be shared. The
optional font is opened on this machine. The target glyph is not needed.
"""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from functools import lru_cache
from pathlib import Path
import json
import zlib

import numpy as np

from elastic_curves import Contours
from sources import ROOT, HERE, hash_of
from tip_arcs import curves, extract
from tip_harvest import FAMILIES
from tip_edges import features
from tip_joint_record import describe, record as native_record
from tip_priors import dense, signature, edge_set
from tip_labels import CHARS
from tip_matrix import encode, format_query
from tip_mass import measure, proof, LETTERS


def zip32(data):
    return b64encode(zlib.compress(np.ascontiguousarray(data, dtype="<f4").tobytes(), 9)).decode(
        "ascii"
    )


@lru_cache(maxsize=1)
def bundle_data(file):
    # The standalone page is sufficient. Do not open a network URL or
    # execute any of the HTML in order to prepare a personal hand.
    text = file.read_text()
    data = json.loads(
        text.split('<script id="tip-data" type="application/json">', 1)[1].split("</script>", 1)[0]
    )
    raw = np.frombuffer(zlib.decompress(b64decode(data["origin"])), dtype="<f4")
    if len(raw) != 194 * 41 + 40:
        raise ValueError("wrong coordinate table")
    return data["basis"], (raw[:194], raw[194 : 194 * 41].reshape(40, 194), raw[-40:])


BUNDLE = HERE.parent.parent / "presets/ink-lab/nibs.html"


def table(root):
    folder = root / "nibs"
    if not (folder / "press.npz").exists():
        return bundle_data(BUNDLE)[1]
    with np.load(folder / "press.npz") as f:
        return f["mean"], f["basis"], f["scale"] ** 0.76


def from_observations(root, kind, feat, paths, joins, label, sans):
    summary = np.bincount(kind, minlength=4)
    if summary.min() == 0 or len(kind) > 128:
        raise ValueError("each kind must have at least one demonstration, at most 128 in all")
    mean, basis, scale = table(root)
    query = format_query(feat, kind)
    code = (encode(paths, feat) - mean) @ basis.T / scale
    rows = np.column_stack([query, code])
    return dict(
        name=label,
        sans=sans,
        counts=summary.tolist(),
        rows=zip32(rows),
        joins=zip32(signature(kind, joins)),
    )


def builtin(root, name, label, sans):
    folder = root / "nibs" / ("data" if name in FAMILIES else "dev")
    with np.load(folder / (name + ".npz")) as f:
        ids = f["row"][:, 1] == 4
        return from_observations(
            root,
            f["row"][ids, 2],
            f["feat"][ids],
            f["target"][ids],
            edge_set(root, name)[ids],
            label,
            sans,
        )


def extract_reference(root, file, label, sans):
    marks = json.loads((HERE / "tip-probes.json").read_text())["hints"]
    extra = json.loads((HERE / "tip-practice.json").read_text())
    marks.update(extra["hints"])
    batch = sorted(CHARS["probes"]) + sorted(extra["letters"])
    targets = []
    samples = []
    reader = Contours(file)
    symbols = []
    joint = []
    index = [0]
    straight = []
    cards, main_roles = {}, set()
    try:
        for letter, c in enumerate(batch):
            if ord(c) not in reader.map:
                continue
            rings = curves(reader.get(c))
            if c in LETTERS and rings:
                cards[c] = proof(rings)
            if c not in marks:
                continue
            for t in extract(rings, marks[c][1]):
                f = np.r_[t.anchor, t.depth, t.width, t.run.ravel()].astype("float32")
                targets.append((letter, t.kind, f, t.path.astype("float32")))
                line, knots = features(rings[t.layer], t.kind, (t.before, t.after), f, t.path)
                samples.extend(native_record(describe(knots, line)))
                if letter < 16:
                    main_roles.add(t.kind)
                elif t.kind in main_roles or len(symbols) >= 128:
                    continue
                symbols.append((t.kind, f, t.path.astype("float32")))
                straight.append(line)
                joint.extend(knots)
                index.append(len(joint))
    finally:
        reader.close()
    if not symbols:
        raise ValueError("no usable demonstrations from " + "".join(CHARS["probes"]))
    edges = dense(
        np.asarray(index), np.asarray(joint, np.float32).reshape(-1, 8), np.stack(straight)
    )
    record = from_observations(root, *map(np.stack, zip(*symbols)), edges, label, sans)
    letter, kind, f, path = map(np.stack, zip(*targets))
    mean, basis, scale = table(root)
    value = (encode(path, f) - mean) @ basis.T / scale
    assert len(kind) <= 384
    record["sheet"] = zip32(np.column_stack([letter, kind, f, value]))
    record["turns"] = zip32(samples)
    mass = measure(cards)
    if mass:
        record["mass"] = mass
    return record


def main(a):
    if len(a.name) > 40 or any(ord(c) < 32 for c in a.name):
        raise ValueError("name must be a short text label")
    form = extract_reference(a.root, a.font, a.name, a.gothic)
    source = a.root / "nibs" / "matrix.json"
    stamp = (
        hash_of(source)
        if source.exists() and (source.parent / "press.npz").exists()
        else bundle_data(BUNDLE)[0]
    )
    data = {"schema": "moji-tip-reference-1", "basis": stamp, "sample": form}
    # Save to a new path. Keep the original font and its metadata private.
    with a.output.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False)
        stream.write("\n")
    print(a.output, form["counts"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("font", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--name", default="自分の手本")
    p.add_argument("--gothic", action="store_true")
    main(p.parse_args())

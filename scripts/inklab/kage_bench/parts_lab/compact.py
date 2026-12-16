"""Prepare the local reader. Dictionary selection uses only the training layouts.

The labels and full-precision training views stay on disk. The payload has
two quantized networks, per-component search features and a closed set of
GlyphWiki definitions. No teacher images, GJ drafts or user prints.
"""

import gzip
import json
import struct
from argparse import ArgumentParser
from collections import Counter
from hashlib import blake2b, sha256
from pathlib import Path

import numpy as np
from safetensors.numpy import load_file
from sources import hash_of

from . import HOME
from .library import symbol


def lexical_rows(idx, dictionary, labels):
    # Reuse the neural vector of an identical isolated print, but keep
    # each spelling and its actual transitive KAGE dependencies distinct.
    from .library import atlas

    _, masks, _ = atlas()

    def token(i):
        return blake2b(masks[i], digest_size=16).digest()

    row = {token(k): i for i, k in enumerate(dictionary[:, 0])}
    assert len(row) == len(dictionary)
    wanted = set(labels)
    for k, (name, *_) in enumerate(idx):
        if ord(symbol(name)) not in wanted:
            continue
        i = row.get(token(k))
        if i is None:
            continue
        if not np.array_equal(masks[k], masks[dictionary[i, 0]]):
            raise ValueError("hash collision")
        yield i, name


def choose(out, roles=False):
    idx = [
        json.loads(s) for s in (HOME / "source/index.jsonl").read_text().splitlines()
    ]
    data = np.load(HOME / "layout.npz")["entry"]
    train = data[data[:, 6] == 0]
    # Counts only by role and base. No parent codes / full pairs are exported.
    occurrences = Counter()
    for row in train:
        children = idx[row[0]][2][1]
        for j, c in enumerate(children[::-1] if row[3] else children):
            if roles:
                c = c.split("@")[0]
            occurrences[(c, 2 * int(row[2]) + j)] += 1
    dictionary = np.load(HOME / "dictionary.npz")["items"]
    labels = np.unique(train[:, 4:6])
    if roles:
        entries = list(lexical_rows(idx, dictionary, labels))
    else:
        entries = [
            (i, idx[dictionary[i, 0]][0])
            for i in np.flatnonzero(np.isin(dictionary[:, 1], labels))
        ]
    keep = np.asarray([i for i, _ in entries])
    shelf = []
    for i, label in entries:
        item = dictionary[i]
        if not roles and ord(symbol(label)) != item[1]:
            raise ValueError("label mismatch")
        shelf.append(
            (label, item[3:].tolist(), [occurrences[label, t] for t in range(4)])
        )
    if len({v[0] for v in shelf}) != len(keep):
        raise ValueError("ambiguous index")
    out.mkdir(parents=True, exist_ok=True)
    (out / "part-list.txt").write_text("".join(s[0] + "\n" for s in shelf))
    np.save(out / "part-rows.npy", keep)
    (out / "part-keys.json").write_text(json.dumps(shelf, separators=(",", ":")))
    print(len(train), len(keep), len(np.unique(dictionary[keep, 1])), flush=True)


def network(name):
    tensors = load_file(HOME / name / "model.safetensors")
    order = []

    def block(prefix):
        for part in ("base.0", "base.1", "conv.0", "conv.1", "conv.3"):
            order.append(prefix + "." + part)

    for p in "abc":
        block(p)
    if name == "split":
        order.extend(["dense.1", "dense.2", "decision", "context"])
        for p in ("merge", "fine", "tip"):
            block(p)
        order.append("output")
    else:
        order.extend(["out.1", "out.2"])
    raw = bytearray()
    for key in order:
        for end in ("weight", "bias"):
            x = tensors.pop(key + "." + end)
            if x.dtype != np.float32 or not np.isfinite(x).all():
                raise ValueError("invalid weight")
            scale = max(1e-10, float(np.abs(x).max()) / 32767.0)
            y = np.rint(x / scale).clip(-32767, 32767).astype("<i2")
            raw.extend(struct.pack("<If", x.size, scale))
            raw.extend(y.tobytes())
    if tensors:
        raise ValueError("unhandled keys")
    return raw


def build(out):
    names = json.loads((out / "part-keys.json").read_bytes())
    defs = json.loads((out / "definitions.json").read_bytes())
    rows = np.load(out / "part-rows.npy")
    if len(rows) != len(names) or any(v[0] not in defs for v in names):
        raise ValueError("incomplete library")
    index = np.load(HOME / "index.npz")
    if str(index["dictionary"]) != hash_of(HOME / "dictionary.npz") or str(
        index["model"]
    ) != hash_of(HOME / "model/model.safetensors"):
        raise ValueError("stale features")
    bank = index["bank"][rows]
    table = np.load(HOME / "dictionary.npz")["ink"][rows]
    vector = np.clip(
        np.rint(127 * bank / np.max(abs(bank), axis=1, keepdims=True)), -127, 127
    ).astype(np.int8)
    # Average pooled 24 by 24 thumbnails at 4 bits per pixel.
    soft = (
        table.reshape(-1, 24, 2, 24, 2)
        .sum((2, 4), dtype=np.uint16)
        .reshape(len(rows), -1)
    )
    soft = ((soft + 34) // 68).clip(0, 15).astype(np.uint8)
    pixels = soft[:, ::2] + 16 * soft[:, 1::2]
    assert vector.shape == (len(rows), 192) and pixels.shape == (len(rows), 288)
    body = json.dumps(
        {"keys": names, "definitions": defs},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    raw = (
        b"MOJIDB10"
        + network("split")
        + network("model")
        + struct.pack("<I", len(rows))
        + vector.tobytes()
        + pixels.tobytes()
        + body
    )
    dest = out / "parts.gz"
    dest.write_bytes(gzip.compress(raw, compresslevel=7, mtime=0))
    meta = {
        "bytes": len(raw),
        "sha256": sha256(raw).hexdigest(),
        "compressed": dest.stat().st_size,
        "compressedSha256": hash_of(dest),
        "parts": len(rows),
        "labels": len({symbol(n) for n, _, _ in names}),
        "definitions": len(defs),
        "atlas": json.loads((HOME / "inputs.json").read_bytes())["hash"],
        "networks": {
            n: hash_of(HOME / n / "model.safetensors") for n in ("model", "split")
        },
    }
    (out / "parts.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(meta, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("choose", "build"))
    p.add_argument("out", type=Path)
    p.add_argument(
        "--roles",
        action="store_true",
        help="retain named aliases for position frequency estimation",
    )
    a = p.parse_args()
    if a.action == "choose":
        choose(a.out, a.roles)
    else:
        build(a.out)

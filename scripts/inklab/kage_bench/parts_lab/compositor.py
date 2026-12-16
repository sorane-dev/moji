"""Propose editable, reference-only KAGE from a dark impression on a square.

Each query contains a label, an ink mask and no old definition. The holdout
uses only a face absent from training. The target code restricts access, it
cannot score a program. Fit with the CLI's "compose-ink" subcommand.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np
from sources import hash_of

from . import HOME
from .library import is_kanji, symbol
from .lookup import Library
from .partition import restore
from .suggest import decode

METHODS = ("seam-hist", "net-blend")


def query(path):
    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if (
        raw is None
        or raw.dtype != np.uint8
        or raw.shape[0] != raw.shape[1]
        or raw.shape[0] < 32
    ):
        raise ValueError(
            "expected a square, 8-bit grayscale or RGB(A), at least 32 pixels"
        )
    if raw.ndim == 2:
        ink = 255 - raw
    else:
        ink = 255 - cv2.cvtColor(
            raw, cv2.COLOR_BGRA2GRAY if raw.shape[2] == 4 else cv2.COLOR_BGR2GRAY
        )
        if raw.shape[2] == 4:
            ink = np.uint8(np.rint(ink.astype(float) * raw[:, :, 3] / 255))
    ink = cv2.resize(ink, (128, 128), interpolation=cv2.INTER_AREA)
    if np.sum(ink > 90) < 24 or ink.mean() > 200:
        raise ValueError("image must show dark ink on white paper")
    return ink[None]


def unseen(group):
    # Use the same two-part set as the recognition audit. Exclude *all*
    # exact training layouts with the same ordered pair, including aliases.
    truth = np.load(HOME / "benchmark" / group / "noto.npz")["truth"]
    entire = np.load(HOME / "layout.npz")["entry"]
    training = set(map(tuple, entire[entire[:, 6] == 0][:, [2, 4, 5]]))
    return np.stack([r for r in truth if tuple(r[[2, 4, 5]]) not in training])


def printed(codes, font):
    with np.load(HOME / "teachers" / (font + ".npz")) as s:
        locate = {ord(c): j for j, c in enumerate(s["c"])}
        return s["ink"][[locate[int(c)] for c in codes]]


def run(a):
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.png:
        if a.exclude and not is_kanji(ord(a.exclude)):
            raise ValueError("expected a single CJK code for exclusion")
        images = query(a.png)
        codes = [ord(a.exclude) if a.exclude else None]
        preset = "user"
        digest = hash_of(a.png)
    else:
        if a.exclude:
            raise ValueError("holdout chooses its own exclusions")
        codes = [int(c) for c in unseen(a.holdout)[:, 1]]
        images = printed(codes, "shippori")
        preset = a.holdout
        digest = hash_of(HOME / "teachers/shippori.npz")
    lib = Library(a.device)
    net = restore(HOME / "split", a.device)
    a.out.mkdir(parents=True)
    dst = a.out / "ink.bin"
    images.tofile(dst)
    manifest = {
        "format": 1,
        "reviewOnly": True,
        "suite": preset,
        "n": len(codes),
        "source": digest,
        "masks": hash_of(dst),
        "side": 128,
        "variants": a.variants,
        "atlas": json.loads((HOME / "inputs.json").read_bytes())["hash"],
        "models": [hash_of(HOME / m / "model.safetensors") for m in ("model", "split")],
        "index": hash_of(HOME / "index.npz"),
        "methods": {},
    }
    for method in a.method or ["net-blend"]:
        out = a.out / (method + ".jsonl")
        with out.open("x") as f:
            for offset in range(0, len(images), 128):
                im = images[offset : offset + 128]
                block = codes[offset : offset + 128]
                beams, _ = decode(
                    lib, im, net, a.variants, control=method, forbidden=block
                )
                for j, (pic, excluded) in enumerate(zip(im, block, strict=True)):
                    drafts = beams[j]
                    if excluded is not None and any(
                        ord(symbol(t["name"])) == excluded
                        for q in drafts
                        for t in q["parts"]
                    ):
                        raise ValueError("target consulted as a child")
                    record = {
                        "ink": sha256(pic.tobytes()).hexdigest(),
                        "omit": excluded,
                        "drafts": drafts,
                    }
                    print(json.dumps(record, separators=(",", ":")), file=f)
                print(method, offset + len(im), len(images), flush=True)
        manifest["methods"][method] = hash_of(out)
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    s = p.add_mutually_exclusive_group(required=True)
    s.add_argument("--holdout", choices=["test", "val", "extra"])
    s.add_argument("--png", type=Path, help="dark glyph in a full em square")
    p.add_argument(
        "--exclude", help="optional single character to exclude in a custom print"
    )
    p.add_argument("--device", default="cuda")
    p.add_argument("--method", action="append", choices=METHODS)
    p.add_argument("--variants", type=int, default=8, choices=range(2, 17))
    run(p.parse_args())

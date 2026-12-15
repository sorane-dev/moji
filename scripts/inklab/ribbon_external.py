"""A separate reference-only evaluation of the fixed preset selection rule."""

from urllib.parse import quote
from urllib.request import urlopen
from hashlib import sha256
from pathlib import Path

import numpy as np

from kana_data import QUERY
from panel_context import read_json, PLATES
from print_data import Face
from sources import HERE, GOOGLE, hash_of

CODES = read_json(HERE / "kana-transfer.json")
APACHE = ("kosugi", "kosugimaru")


def trial(root):
    for key, entries in CODES.items():
        folder = root / "sources/transfer" / key
        folder.mkdir(exist_ok=True, parents=True)
        prefix = GOOGLE.replace("/ofl/", "/apache/") if key in APACHE else GOOGLE
        for filename, digest in entries.items():
            path = folder / filename
            if not path.exists():
                data = urlopen(prefix + key + "/" + quote(filename), timeout=120).read()
                if sha256(data).hexdigest() != digest:
                    raise ValueError(f"{key}/{filename} changed")
                path.write_bytes(data)
            assert hash_of(path) == digest
        for filename in entries:
            if not filename.endswith(".ttf"):
                continue
            font = Face(folder / filename)
            intake = PLATES["kana"]
            images = [font.draw(c) for c in intake + QUERY]
            absent = [c for c, x in zip(intake + QUERY, images, strict=True) if x is None]
            if absent:
                print("Lacks required characters", filename, len(absent), flush=True)
                continue
            part = "related" if key == "shipporiminchob1" else "other"
            yield (
                part,
                Path(filename).stem,
                np.stack(images[: len(intake)]),
                np.stack(images[len(intake) :]),
            )


def evaluate(support):
    """Select only using out-of-fold predictions of supplied references."""
    scores = np.array([r["scores"] for r in support if "scores" in r])[:, :, 1]
    assert len(scores) >= 2
    # This regularizes against variation between glyphs. Folds share inputs,
    # so the penalty does not represent an independent confidence interval.
    gain = scores - scores[:, 1, None]
    diff = gain.mean(axis=0)
    se = gain.std(axis=0, ddof=1) / np.sqrt(len(scores))
    conservative = diff - se
    best = int(conservative.argmax()) if conservative.max() > 1e-12 else 1
    direct = int(diff.argmax()) if diff.max() > 1e-12 else 1
    return dict(chosen=best, raw=direct, gain=diff.tolist(), se=se.tolist(), n=len(scores))

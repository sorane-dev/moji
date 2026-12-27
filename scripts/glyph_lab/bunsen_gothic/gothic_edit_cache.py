"""Store small verified TTF batches so a long optical pass can be resumed."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools import __version__ as fonttools_version
from fontTools.ttLib import TTFont

if __package__:
    from .gothic_data import digest
    from .gothic_repair import Entry, save_subset
else:
    from gothic_data import digest
    from gothic_repair import Entry, save_subset


def signature(font_hash, original):
    root = Path(__file__).resolve().parent
    names = (
        "edit_cache",
        "crisp",
        "strokes",
        "geometry",
        "spikes",
        "quality",
        "screen",
        "stability",
        "contacts",
        "repair",
        "optical",
        "regular",
        "fit",
    )
    files = [root / f"gothic_{s}.py" for s in names] + [
        root / "gothic_geometry.cc",
        root.parent / "compact_health.h",
    ]
    return {
        "input": font_hash,
        "mj": digest(original),
        "code": {p.name: digest(p) for p in files},
        "opencv": cv2.__version__,
        "numpy": np.__version__,
        "fonttools": fonttools_version,
        "freetype": ft.version(),
    }


def key_for(version, ids, masks):
    signature = hashlib.sha256(json.dumps([version, ids], sort_keys=True).encode())
    for mask in masks:
        if mask.dtype != np.uint8 or mask.shape != (256, 256):
            raise ValueError("Invalid optical target shape")
        signature.update(mask.tobytes())
    if len(ids) != len(masks) or len(set(ids)) != len(ids):
        raise ValueError("Inconsistent optical batch")
    return signature.hexdigest()


def store(path, key, rows, source):
    entries = {i: chosen[0] for i, chosen, _ in rows if chosen}
    stream = io.BytesIO()
    if entries:
        save_subset(entries, source, stream)
    bits = stream.getvalue()
    info = json.dumps(
        [
            key,
            [
                [i, chosen[1] if chosen else None, reasons]
                for i, chosen, reasons in rows
            ],
        ],
        allow_nan=False,
    )
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        target = Path(temp) / "block.npz"
        np.savez_compressed(
            target,
            info=info,
            font=np.frombuffer(bits, dtype=np.uint8),
            checksum=hashlib.sha256(info.encode() + bits).hexdigest(),
        )
        target.replace(path)


def load(path, key, ids):
    with np.load(path, allow_pickle=False) as z:
        info = z["info"].item()
        bits = z["font"].tobytes()
        if hashlib.sha256(info.encode() + bits).hexdigest() != z["checksum"].item():
            raise ValueError("Corrupt optical cache")
    version, rows = json.loads(info)
    if version != key or [r[0] for r in rows] != list(ids):
        raise ValueError("Wrong optical batch or inputs")
    keep = [i for i, record, _ in rows if record is not None]
    entries = {}
    if keep:
        with TTFont(io.BytesIO(bits)) as font:
            if (
                len(font.getGlyphOrder()) != len(keep) + 1
                or font["head"].unitsPerEm != 2048
            ):
                raise ValueError("Inconsistent cached font")
            for j, i in enumerate(keep, 1):
                name = font.getGlyphName(j)
                entries[i] = Entry(
                    font["glyf"][name],
                    font["gvar"].variations[name],
                    font["hmtx"][name],
                )
    elif bits:
        raise ValueError("Unexpected cached font")
    return [
        (i, (entries[i], record) if record is not None else None, Counter(reasons))
        for i, record, reasons in rows
    ]

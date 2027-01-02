"""Read-through cache of measurements by registered figure and outline.

Reference files are pinned as a whole. The local output is static TrueType,
so unhinted rasterization of a simple glyph depends on its own glyf bytes,
horizontal metrics, em and render parameters. On other outline types require
a new full-font match. Checksums and a fresh run remain release checks.
"""

from __future__ import annotations

import hashlib
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import fontTools
import freetype as ft
import numpy as np
from bunsen_gothic import gothic_quality
from fontTools.ttLib import TTFont
from noto_parts import check, sha

from . import local, structure


def profile():
    """Only keep measures across identical algorithms and library builds."""
    signatures = [
        sha(Path(__file__).with_name(name + ".py"))
        for name in ("cache", "scan", "structure", "local")
    ]
    return hashlib.sha256(
        repr(
            (
                signatures,
                sha(Path(gothic_quality.__file__)),
                ft.version(),
                fontTools.__version__,
                np.__version__,
                cv2.getBuildInformation(),
            )
        ).encode()
    ).hexdigest()


def outlines(inputs, current, specs):
    file, member, digest = inputs[current]
    ref, other = ("ipa", "km") if current == "om" else ("ac", "kg")
    with TTFont(file, fontNumber=member, lazy=True) as f:
        base = hashlib.sha256()
        base.update(
            repr(
                (
                    current,
                    inputs[ref][1:],
                    inputs[other][1:],
                    member,
                    f["head"].unitsPerEm,
                    f["head"].flags,
                )
            ).encode()
        )
        if "glyf" not in f or "fvar" in f:
            base.update(digest.encode())
            glyphs = None
        else:
            glyphs = memoryview(f.reader["glyf"])
            locs = f["loca"].locations
            order = f.getGlyphOrder()
            metrics = f["hmtx"].metrics
        for i, (label, _, a, k, b) in enumerate(specs):
            if label.startswith("MJ") != (current == "om"):
                continue
            h = base.copy()
            h.update(label.encode())
            h.update(struct.pack(">HHH", a, k, b))
            if glyphs is not None:
                raw = glyphs[locs[b] : locs[b + 1]]
                if len(raw) < 10 or raw[0] & 128:  # Empty or composite
                    h.update(digest.encode())
                else:
                    h.update(struct.pack(">Hh", *metrics[order[b]]))
                    h.update(raw)
            yield i, h.digest()


def signatures(faces, specs):
    table = np.zeros(len(specs), dtype="S32")
    for current in ("om", "og"):
        for i, key in outlines(faces, current, specs):
            table[i] = key
    check(np.all(table != b""), "Missing outline cache key")
    return table


def read(path, keys, values):
    if not path.is_file():
        return np.zeros(len(keys), dtype=bool)
    with np.load(path, allow_pickle=False) as saved:
        before, old = saved["keys"], saved["measures"]
        check(
            before.dtype == keys.dtype
            and before.shape == keys.shape
            and old.dtype == values.dtype
            and old.shape == values.shape
            and np.isfinite(old).all(),
            "Invalid structural cache. Remove it or choose a new directory.",
        )
        hits = keys == before
        values[hits] = old[hits]
        return hits


def write(path, keys, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        fresh = Path(temp) / "scan.npz"
        np.savez(fresh, keys=keys, measures=values)
        os.replace(fresh, path)


def apply(faces, specs, jobs, folder, evaluate):
    if folder is None:
        return evaluate(faces, specs, jobs)
    path = folder / ("structure-" + profile() + ".npz")
    keys = signatures(faces, specs)
    vals = np.empty(
        (len(keys), len(structure.FIELDS) + 48 + local.LENGTH), dtype=np.float32
    )
    hits = read(path, keys, vals)
    pending = [entry for entry, hit in zip(specs, hits, strict=True) if not hit]
    print(f"Structural cache: {hits.sum()} reused, {len(pending)} to scan", flush=True)
    if pending:
        vals[~hits] = evaluate(faces, pending, jobs)
        write(path, keys, vals)
    return vals

#!/usr/bin/env python3
"""Independent, unhinted FreeType checks on private KAGE test volumes.
Requires freetype-py, fonttools, numpy and opencv-python-headless.
The same three thresholds and pixel area scaling as the Ink Lab holdout.
"""

import argparse
import logging
import json
from collections import Counter
from ctypes import string_at
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import freetype as ft
import numpy as np
from finish_plan import covered, overlaps, require
from fontTools.ttLib import TTFont

LEVELS = (102, 77, 128)
TAGS = ("missing_marks", "opened_counters", "new_counters")
GRIDS = ((256, 0.0), (512, 0.0), (512, 0.5), (384, 0.25), (768, 0.0), (1024, 0.75))
EXTRA = ((640, 0.375), (896, 0.125))
STYLES = (
    "regular",
    "light",
    "medium",
    "book",
    "book-light",
    "book-medium",
    "wide",
    "gothic",
)


def ascent(font):
    if "OS/2" in font:
        o = font["OS/2"]
        a = o.sTypoAscender / font["head"].unitsPerEm
        d = o.sTypoDescender / font["head"].unitsPerEm
        if abs(a - d - 1) < 0.05 and 0.7 < a <= 1:
            return a
    return 0.88


class Face:
    def __init__(self, path, n, index=0, weight=None):
        font = TTFont(path, fontNumber=index, lazy=True)
        self.ascent = ascent(font)
        font.close()
        self.face = ft.Face(str(path), index=index)
        if weight is not None:
            axes = self.face.get_variation_info().axes
            self.face.set_var_design_coords(
                [weight if ax.tag == "wght" else ax.default for ax in axes]
            )
        self.n = n
        self.face.set_pixel_sizes(0, n)
        baseline = round(self.ascent * n)
        self.face.set_transform(
            ft.Matrix(65536, 0, 0, 65536),
            ft.Vector(0, round((baseline - self.ascent * n) * 64)),
        )
        self.baseline = baseline

    def draw(self, ch):
        return self.draw_gid(self.face.get_char_index(ord(ch)))

    def draw_gid(self, gid):
        n = self.n
        f = self.face
        if not gid:
            return None
        f.load_glyph(
            gid,
            ft.FT_LOAD_RENDER
            | ft.FT_LOAD_NO_HINTING
            | ft.FT_LOAD_NO_AUTOHINT
            | ft.FT_LOAD_NO_BITMAP,
        )
        g = f.glyph
        x = g.bitmap_left
        y = self.baseline - g.bitmap_top
        bm = g.bitmap
        h, w, p = bm.rows, bm.width, bm.pitch
        if not (w and h) or x >= n or y >= n or x + w <= 0 or y + h <= 0:
            return None
        data = np.frombuffer(
            string_at(bm._FT_Bitmap.buffer, h * p), dtype=np.uint8
        ).reshape(h, p)[:, :w]
        arr = np.zeros((n, n), np.uint8)
        a, b = max(x, 0), max(y, 0)
        c, d = min(x + w, n), min(y + h, n)
        arr[b:d, a:c] = data[b - y : d - y, a - x : c - x]
        return arr if arr.any() else None


def placed(source, side, phase):
    face = Face(source, side)
    face.face.set_transform(
        ft.Matrix(65536, 0, 0, 65536),
        ft.Vector(
            round(phase * 64), round((face.baseline - face.ascent * side - phase) * 64)
        ),
    )
    return face


@dataclass
class Regions:
    ids: np.ndarray
    size: np.ndarray
    first: np.ndarray
    area_scale: int


def regions(bitmap, ink):
    image = np.ascontiguousarray(bitmap, np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(
        image, 8 if ink else 4, cv2.CV_32S, cv2.CCL_WU
    )
    size = stats[:, cv2.CC_STAT_AREA].copy()
    size[0] = 0
    if not ink:
        border = np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]]
        size[border] = 0
    scale = bitmap.size // (128 * 128)
    require(scale * 128 * 128 == bitmap.size, "unexpected grid")
    size[size < (12 if ink else 4) * scale] = 0
    ids = labels.ravel()
    first = np.full(n, ids.size, np.int32)
    np.minimum.at(first, ids, np.arange(ids.size, dtype=np.int32))
    # SAUF assigns labels in the same row-major order used by the Rust BFS.
    keep = np.flatnonzero(size)
    require(np.all(np.diff(first[keep]) > 0), "inconsistent component order")
    return Regions(np.where(size[ids] > 0, ids, 0), size, first, scale)


def absent(boxes, other):
    count = len(boxes.size)
    keys = boxes.ids + count * other.ids
    overlap = np.bincount(keys, minlength=count * len(other.size)).reshape(-1, count)
    overlap[:, 0] = 0
    matched = overlap[1:].argmax(1)
    result = boxes.size >= 32 * boxes.area_scale
    result[matched] = False
    return np.flatnonzero(result)


def at(ref, img, t):
    ref_ink = regions(ref >= t, True)
    where = np.bincount(ref_ink.ids[img.ravel() >= t], minlength=len(ref_ink.size))
    lost = np.flatnonzero((ref_ink.size > 0) & (where == 0))
    a = regions(ref < t, False)
    b = regions(img < t, False)
    return [(ref_ink, lost), (a, absent(a, b)), (b, absent(b, a))]


def locate(ref, img):
    require(
        ref.shape == img.shape and ref.shape[0] == ref.shape[1], "bad mask dimensions"
    )
    side = ref.shape[0]
    original = at(ref, img, LEVELS[0])
    for t in LEVELS[1:]:
        if not any(len(ids) for _, ids in original):
            break
        for i, ((reg, labs), (peer, found)) in enumerate(
            zip(original, at(ref, img, t), strict=True)
        ):
            # Same bidirectional seed containment as retain_matching_regions.
            keep = np.isin(peer.ids[reg.first[labs]], found) | np.isin(
                labs, reg.ids[peer.first[found]]
            )
            original[i] = (reg, labs[keep])
    out = []
    for kind, (reg, ids) in enumerate(original):
        for key in ids:
            y, x = divmod(np.flatnonzero(reg.ids == key), side)
            rect = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)]
            out.append({"kind": TAGS[kind], "rect": rect, "area": len(x)})
    return out


def changed(original, proposal):
    # For a stability claim, only count warnings with no possible match anywhere.
    added = not covered(original, proposal)
    fixed = [w for w in original if all(not overlaps(w, z) for z in proposal)]
    return added, fixed


def issue_list(face, cp, ground):
    image = face.draw(chr(cp))
    require(image is not None, "missing proof tile")
    return locate(ground, image)


def normal(w, side):
    return {**w, "rect": [n / side for n in w["rect"]]}


def evaluate(row, folder, source, extra):
    grids = GRIDS + EXTRA if extra else GRIDS
    proposed = row["proposals"]
    clean = [
        p
        for p in proposed
        if not p["proof"]["regressions"] and p["proof"]["improvements"]
    ]
    if not clean:
        return []
    checks = {p["tile"]: {"added": [], "fixed": {}, "grids": len(grids)} for p in clean}
    paths = {}
    for label in STYLES:
        for fmt in ("ttf", "otf"):
            name = sha256(row["name"].encode()).hexdigest() + f"-{label}.{fmt}"
            file = folder / name
            require(
                sha256(file.read_bytes()).hexdigest() == row["proof_files"][name],
                f"file mismatch {name}",
            )
            paths[label, fmt] = file
    for side, phase in grids:
        base = placed(source, side, phase).draw(chr(row["cp"]))
        require(base is not None, "missing GJ reference")
        for (style, fmt), path in paths.items():
            face = placed(path, side, phase)
            before = issue_list(face, 0xE000, base)
            for tile, result in checks.items():
                after = issue_list(face, tile, base)
                added, fixed = changed(before, after)
                if added:
                    result["added"].append([style, fmt, side, phase])
                result["fixed"].setdefault(style, []).append(
                    [normal(w, side) for w in fixed]
                )
    out = []
    for p in clean:
        result = checks[p["tile"]]
        stable = []
        hits = {}
        for label, records in result.pop("fixed").items():
            hits[label] = sum(bool(c) for c in records)
            if not all(
                label + "/" + fmt in p["proof"]["improvements"]
                for fmt in ("ttf", "cff")
            ):
                continue
            for w in records[0]:
                if all(any(overlaps(w, t) for t in z) for z in records[1:]):
                    stable.append([label, w["kind"]])
        outcome = (
            "regression" if result["added"] else "stable" if stable else "sensitive"
        )
        out.append(
            {
                "figure": row["figure"],
                "name": row["name"],
                "edit": p["edit"],
                "original": row["original"],
                "candidate": p["candidate"],
                "status": row["status"],
                "hits": hits,
                "stable": stable,
                "result": outcome,
                "tile": p["tile"],
                **result,
            }
        )
    return out


def run(args):
    cv2.setNumThreads(1)
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    raw = args.report.read_bytes()
    report = json.loads(raw)
    require(
        report.get("format") == 1 and report.get("review_only") is True,
        "not a review report",
    )
    rows = []
    with TemporaryDirectory() as tmp:
        with ZipFile(args.acgjm) as z:
            choices = [n for n in z.namelist() if n.split("/")[-1] == "acgjm.ttf"]
            require(len(choices) == 1, "ambiguous acgjm.ttf")
            data = z.read(choices[0])
        require(
            sha256(data).hexdigest() == report["reference"], "different GJ reference"
        )
        src = Path(tmp) / "source.ttf"
        src.write_bytes(data)
        for row in report["rows"]:
            results = evaluate(row, args.proofs_dir, src, args.extra)
            if results:
                print(
                    row["figure"],
                    [
                        (r["tile"], r["result"], len(r["stable"]), len(r["added"]))
                        for r in results
                    ],
                    flush=True,
                )
            rows.extend(results)
    summary = Counter(r["result"] for r in rows)
    doc = {
        "format": 1,
        "report": sha256(raw).hexdigest(),
        "freetype": ft.version(),
        "grids": GRIDS + EXTRA if args.extra else GRIDS,
        "items": rows,
        "summary": summary,
    }
    with args.out.open("x") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    print(summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("report", "proofs_dir", "acgjm", "out"):
        p.add_argument(key, type=Path)
    p.add_argument(
        "--extra",
        action="store_true",
        help="test 640 and 896 pixels with two additional phases",
    )
    run(p.parse_args())

#!/usr/bin/env python3
"""Independent, unhinted FreeType checks on private KAGE test volumes.
Requires freetype-py, fonttools, numpy and opencv-python-headless.
The same three thresholds and pixel area scaling as the Ink Lab holdout.
"""

import argparse
import json
import logging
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
from fontTools.ttLib import TTFont

from finish_plan import covered, overlaps, require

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

FRAMES = (
    "frame",
    "frame-wide",
    "combined",
    "combined-wide",
    "combined-light",
    "combined-medium",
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


def at(ref, img, t, cache):
    if t not in cache:
        cache[t] = (regions(ref >= t, True), regions(ref < t, False))
    ref_ink, a = cache[t]
    where = np.bincount(ref_ink.ids[img.ravel() >= t], minlength=len(ref_ink.size))
    lost = np.flatnonzero((ref_ink.size > 0) & (where == 0))
    b = regions(img < t, False)
    return [(ref_ink, lost), (a, absent(a, b)), (b, absent(b, a))]


def locate(ref, img, cache):
    require(
        ref.shape == img.shape and ref.shape[0] == ref.shape[1], "bad mask dimensions"
    )
    side = ref.shape[0]
    original = at(ref, img, LEVELS[0], cache)
    for t in LEVELS[1:]:
        if not any(len(ids) for _, ids in original):
            break
        for i, ((reg, labs), (peer, found)) in enumerate(
            zip(original, at(ref, img, t, cache), strict=True)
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


def tile_mask(face, cp):
    image = face.draw(chr(cp))
    require(image is not None, "missing proof tile")
    return image


def bridge(mask, site, phase):
    """Return connectivity across the *original* bridge in a narrow strip.

    A point test can hit an antialiased edge or an isolated speck. Instead
    require one 8-connected ink component from 3 KAGE units inside the
    approaching stroke to the axis of the receiving one. The corridor
    extends 2.5 units to either side. Repeat at all three thresholds.
    """
    x, y = site["start"]
    u, v = site["end"]
    if abs(u - x) < abs(v - y):
        x, y, u, v = y, x, v, u
        mask = mask.T
    require(u != x and abs(y - v) < 1e-7, "invalid bridge")
    scale = mask.shape[0] / 200
    a = x - 3 if x < u else x + 3
    a, b = sorted((a, u))
    i, j = (round(z * scale + phase - 0.5) for z in (a, b))
    top = round((y - 2.5) * scale + phase - 0.5)
    bottom = round((y + 2.5) * scale + phase - 0.5)
    if not (0 <= i < j < mask.shape[1] and 0 <= top < bottom < mask.shape[0]):
        return (False,) * len(LEVELS)
    region = mask[top : bottom + 1, i : j + 1]

    def spans(t):
        _, labels = cv2.connectedComponents(
            np.ascontiguousarray(region >= t, np.uint8), connectivity=8
        )
        return bool((set(labels[:, 0]) & set(labels[:, -1])) - {0})

    return tuple(spans(t) for t in LEVELS)


def evidence(ground, old, new, site, phase):
    target, prev, next_ = (bridge(img, site, phase) for img in (ground, old, new))
    fixed = all(target) and not any(prev) and all(next_)
    broken = any(a and b and not c for a, b, c in zip(target, prev, next_, strict=True))
    return fixed, broken


def normal(w, side):
    return {**w, "rect": [n / side for n in w["rect"]]}


def components(row):
    """Check rejected component drafts too. Never remove a native veto."""
    trials = []
    for version in row["composition"]["alternatives"]:
        text = (version.get("graft") or version.get("spacing") or version["fit"])[
            "kage"
        ]
        trial = {
            "edit": {"draft": version["fit"]["draft"]["id"]},
            "candidate": sha256(text.encode()).hexdigest(),
            "tile": version["tile"],
            "proof": version["proof"],
            "existing_rule": version["passes_existing_rule"],
            "print_veto": version["proof"]["regressions"],
        }
        trials.append(trial)
    return trials


def evaluate(row, folder, source, extra, finalists=False, frames=False):
    grids = GRIDS + EXTRA if extra else GRIDS
    proposed = row["proposals"]
    clean = [
        p
        for p in proposed
        if not p["proof"]["regressions"] and p["proof"]["improvements"]
    ]
    if "composition" in row:
        clean = components(row)
        if finalists:
            clean = [
                p
                for p in clean
                if p["existing_rule"]
                and not p["print_veto"]
                and p["proof"]["improvements"]
            ]
    if not clean:
        return []
    checks = {p["tile"]: {"added": [], "fixed": {}, "grids": len(grids)} for p in clean}
    bridges = clean[0]["proof"]["bridges"]
    for proposal in clean:
        require(
            proposal["proof"]["bridges"] == bridges, "conflicting original bridge sites"
        )
    for value in checks.values():
        value["joins"] = {}
    paths = {}
    hands = STYLES + FRAMES if frames else STYLES
    require(len(row["proof_files"]) == len(hands) * 2, "wrong number of test volumes")
    for label in hands:
        for fmt in ("ttf", "otf"):
            name = sha256(row["name"].encode()).hexdigest() + f"-{label}.{fmt}"
            file = folder / name
            require(
                sha256(file.read_bytes()).hexdigest() == row["proof_files"][name],
                f"file mismatch {name}",
            )
            paths[label, fmt] = file
    for side, phase in grids:
        cache = {}
        base = placed(source, side, phase).draw(chr(row["cp"]))
        require(base is not None, "missing GJ reference")
        for (style, fmt), path in paths.items():
            face = placed(path, side, phase)
            old = tile_mask(face, 0xE000)
            before = locate(base, old, cache)
            key = style + ("/ttf" if fmt == "ttf" else "/cff")
            for tile, result in checks.items():
                new = tile_mask(face, tile)
                after = locate(base, new, cache)
                for segment in bridges.get(key, []):
                    fixed_bridge, broken = evidence(base, old, new, segment, phase)
                    if broken:
                        result["added"].append([style, fmt, side, phase, "junction"])
                    if fixed_bridge:
                        uid = "/".join(
                            map(str, [style, *segment["start"], *segment["end"]])
                        )
                        result["joins"][uid] = result["joins"].get(uid, 0) + 1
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
        for uid, count in result["joins"].items():
            style = uid.split("/")[0]
            if count == len(grids) * 2 and all(
                style + "/" + fmt in p["proof"]["improvements"]
                for fmt in ("ttf", "cff")
            ):
                stable.append([style, "junction"])
        outcome = (
            "regression" if result["added"] else "stable" if stable else "sensitive"
        )
        if "existing_rule" in p:
            result["existing_rule"] = p["existing_rule"]
            result["print_veto"] = p["print_veto"]
            result["free_type"] = outcome
            if not p["existing_rule"] or p["print_veto"]:
                outcome = "held"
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
        report.get("format") in (1, 2) and report.get("review_only") is True,
        "not a review report",
    )
    require(
        not args.finalists or report["format"] == 2,
        "--finalists requires a component review",
    )
    rows = []
    selected = set(args.figure)
    require(len(selected) == len(args.figure), "duplicate requested GJ")
    require(selected <= {r["figure"] for r in report["rows"]}, "absent requested GJ")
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
            if selected and row["figure"] not in selected:
                continue
            results = evaluate(
                row,
                args.proofs_dir,
                src,
                args.extra,
                args.finalists,
                report.get("frame_checks", False),
            )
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
        "format": report["format"],
        "report": sha256(raw).hexdigest(),
        "freetype": ft.version(),
        "grids": GRIDS + EXTRA if args.extra else GRIDS,
        "items": rows,
        "summary": summary,
    }
    if selected:
        require(report["format"] == 2, "figure filtering requires a component review")
        doc["figures"] = sorted(selected)
    if report["format"] == 2:
        doc["scope"] = "eligible-improvements" if args.finalists else "all"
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
    p.add_argument(
        "--finalists",
        action="store_true",
        help="for a component run, retest only rows with a native improvement that passed every print veto",
    )
    p.add_argument(
        "--figure",
        action="append",
        default=[],
        help="GJ figure name(s) for a partial component audit",
    )
    run(p.parse_args())

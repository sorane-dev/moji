"""Find complete, matching side components of paired IPAex and generated MJ forms."""

from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from scipy.spatial import cKDTree

if __package__:
    from .gothic_data import ROOT, digest, save
    from .gothic_fit import compile_face
    from .gothic_quality import compare_components, components, ink, render, soft_iou
    from .gothic_screen import screen_ids
    from .gothic_sources import Sources
    from .gothic_train import read_split
else:
    from gothic_data import ROOT, digest, save
    from gothic_fit import compile_face
    from gothic_quality import compare_components, components, ink, render, soft_iou
    from gothic_screen import screen_ids
    from gothic_sources import Sources
    from gothic_train import read_split

SIDES = "LRTB"
BOUNDS = ("xMin", "xMax", "yMin", "yMax")


def rings(g):
    start = 0
    for last in g.endPtsOfContours:
        yield slice(start, last + 1)
        start = last + 1


def compose(paths):
    """Keep quadratic points and their winding. No raster retracing."""
    g = Glyph()
    g.coordinates = GlyphCoordinates()
    g.endPtsOfContours = []
    g.flags = bytearray()
    for source, sl in paths:
        if sl.stop - sl.start < 3:
            raise ValueError("Short ring")
        g.coordinates.extend(source.coordinates[sl])
        g.flags.extend(source.flags[sl])
        g.endPtsOfContours.append(len(g.flags) - 1)
    if not g.endPtsOfContours:
        raise ValueError("Missing component")
    g.numberOfContours = len(g.endPtsOfContours)
    g.program = Program()
    g.recalcBounds(None)
    return g


def part(g, ids, *, other=False):
    if (
        not ids
        or list(ids) != sorted(set(ids))
        or min(ids) < 0
        or max(ids) >= g.numberOfContours
    ):
        raise ValueError("Expected distinct ordered ring indices")
    return compose((g, sl) for j, sl in enumerate(rings(g)) if (j in ids) != other)


def sides(g):
    """Conservative projections in the 2048-unit IPAmj/IPAex design space.

    Never cut a source ring. The bounds are proposals only. A retained
    group must also match a paired template and survive recomposition.
    """
    if g.numberOfContours < 2:
        return {}
    # A few IPAmj outlines include one- or two-point contours.
    # Keep such glyphs intact.
    if np.min(np.diff([-1, *g.endPtsOfContours])) < 3:
        return {}
    xy = np.asarray(g.coordinates)
    start = np.r_[0, np.asarray(g.endPtsOfContours[:-1], dtype=int) + 1]
    x, y = np.minimum.reduceat(xy, start, axis=0).T
    X, Y = np.maximum.reduceat(xy, start, axis=0).T
    result = {}
    tests = {
        "L": (x + X < 1210) & (X <= 1050) & (x <= 512),
        "R": (x + X > 2886) & (x >= 998) & (X >= 1536),
        "T": (y + Y > 2320) & (y >= 760) & (Y > 1210),
        "B": (y + Y < 840) & (Y <= 800) & (y < 280),
    }
    for side, use in tests.items():
        if use.all() or not use.any():
            continue
        height = Y[use].max() - y[use].min()
        width = X[use].max() - x[use].min()
        if side in "LR":
            if height < 1350 or width < 310:
                continue
            if (side == "L" and x[~use].min() < 380) or (
                side == "R" and X[~use].max() > 1668
            ):
                continue
        else:
            if width < 1450 or height < 250:
                continue
            if (side == "T" and Y[~use].max() > 1460) or (
                side == "B" and y[~use].min() < 100
            ):
                continue
        result[side] = np.flatnonzero(use).tolist()
    return result


def same_shape(a, b):
    return (
        a.numberOfContours > 0
        and a.numberOfContours == b.numberOfContours
        and a.coordinates == b.coordinates
        and a.endPtsOfContours == b.endPtsOfContours
        and a.flags == b.flags
    )


def descriptor(g):
    return [*(getattr(g, k) for k in BOUNDS), 75 * g.numberOfContours, 2 * len(g.flags)]


def renders(glyphs):
    face = compile_face(glyphs)
    return [render(face, j + 1) for j in range(len(glyphs))]


def registration(a, b):
    """Align for recognition only. Ink may never wrap around the em."""
    m, n = cv2.moments(a), cv2.moments(b)
    if not m["m00"] or not n["m00"]:
        return None
    dx, dy = [round(m[key] / m["m00"] - n[key] / n["m00"]) for key in ("m10", "m01")]
    if max(abs(dx), abs(dy)) > 5:
        return None
    aligned = cv2.warpAffine(
        b, np.float32([[1, 0, dx], [0, 1, dy]]), a.shape[::-1], flags=cv2.INTER_NEAREST
    )
    if ink(aligned) != ink(b):
        return None
    return soft_iou(a, aligned), dx, dy, aligned


def compatible(a, b):
    """For the two Mincho components every substantial region must have a peer."""
    for holes in (False, True):
        x, y = components(a, holes), components(b, holes)
        for u, v in ((x, y), (y, x)):
            change = compare_components(u, v, holes)
            if change.lost or change.merged:
                return False
    return True


@dataclass
class Template:
    cp: int
    gid: int
    side: str
    before: list[int]
    after: list[int]
    serif: Glyph
    sans: Glyph


def templates(rows, src, font):
    with TTFont(src.ipa("m"), lazy=True) as m, TTFont(src.ipa("g"), lazy=True) as g:
        mc, gc = m.getBestCmap(), g.getBestCmap()
        for row in rows:
            cp, i = row["cp"], row["id"]
            a, b = m["glyf"][mc[cp]], g["glyf"][gc[cp]]
            name = font.getGlyphName(i)
            if (
                g.getGlyphID(gc[cp]) != row["target"]
                or not same_shape(font["glyf"][name], b)
                or len(font["gvar"].variations[name]) != 2
            ):
                continue
            choices = sides(b)
            for side, ids in sides(a).items():
                if side not in choices:
                    continue
                target = choices[side]
                x, y = part(a, ids), part(b, target)
                if max(abs(getattr(x, k) - getattr(y, k)) for k in BOUNDS) <= 230:
                    yield Template(cp, i, side, ids, target, x, y)


class Library:
    def __init__(self, items):
        if not items:
            raise ValueError("No paired components")
        self.items = items
        self.sources = renders([v.serif for v in items])
        self.targets = renders([v.sans for v in items])
        self.tree = cKDTree([descriptor(v.serif) for v in items])
        self.bycp = {item.cp: j for j, item in enumerate(items)}
        if len(self.bycp) != len(items):
            raise ValueError("Repeated donor identity")

    def nearest(self, g, codes):
        d, js = self.tree.query(descriptor(g), k=min(16, len(self.items)))
        same = [self.bycp[cp] for cp in codes if cp in self.bycp]
        others = [
            int(j)
            for distance, j in zip(np.atleast_1d(d), np.atleast_1d(js), strict=True)
            if distance <= 105
        ]
        return sorted(set(others + same))

    def match(self, g, source, codes, exclude=None):
        options = []
        for j in self.nearest(g, codes):
            item = self.items[j]
            if item.cp == exclude:
                continue
            rec = registration(source, self.sources[j])
            if rec is None:
                continue
            overlap, dx, dy, _ = rec
            if overlap < 0.86:
                continue
            score = overlap - 0.012 * (abs(dx) + abs(dy))
            options.append((score, overlap, j, dx, dy))
        if not options:
            return None
        ranked = sorted(options, reverse=True)
        # A shared Unicode base is a preference only after a near-exact
        # outline match. An IVS may specify a different radical itself.
        for score, overlap, j, dx, dy in ranked:
            item = self.items[j]
            if item.cp in codes and overlap >= 0.98 and not dx and not dy:
                break
        else:
            score, overlap, j, dx, dy = ranked[0]
        item = self.items[j]
        aligned = registration(source, self.sources[j])[3]
        if not compatible(source, aligned):
            return None
        votes = [
            (soft_iou(self.targets[j], self.targets[k]), self.items[k].gid)
            for _, sim, k, _, _ in ranked
            if k != j and sim >= 0.90
        ]
        agreement, peer = max(votes, default=(0.0, None))
        return {
            "donor": item.gid,
            "cp": item.cp,
            "serif": item.before,
            "sans": item.after,
            "same_base": item.cp in codes,
            "iou": overlap,
            "dx": dx,
            "dy": dy,
            "agreement": agreement,
            "peer": peer,
        }


def catalog(args, font):
    src = Sources(args.proto)
    if font["head"].unitsPerEm != 2048:
        raise ValueError("Expected a 2048-unit MJ face")
    data = json.loads((args.data / "manifest.json").read_text())
    for key, path in [
        ("mj", src.mj),
        ("ipaexm", src.ipa("m")),
        ("ipaexg", src.ipa("g")),
        ("classes", args.proto / "classification.json"),
    ]:
        if data["sources"][key] != digest(path):
            raise ValueError("Incompatible template sources")
    items = list(templates(read_split(args.data, "train"), src, font))
    return {s: Library([t for t in items if t.side == s]) for s in SIDES}


def signature(args):
    return {
        "data": digest(args.data / "manifest.json"),
        "font": digest(args.font),
        "code": digest(Path(__file__)),
    }


def scan(args, ids):
    src = Sources(args.proto)
    classes = json.loads((args.proto / "classification.json").read_text())["rows"]
    with (
        TTFont(args.font, fontNumber=0, lazy=True) as font,
        TTFont(src.mj, lazy=True) as mj,
    ):
        libraries = catalog(args, font)
        if mj.getGlyphOrder() != font.getGlyphOrder():
            raise ValueError("MJ glyph order mismatch")
        for block in itertools.batched(ids, 512):
            pieces = []
            for gid in block:
                g = mj["glyf"][mj.getGlyphName(gid)]
                codes = {seq[0] for seq in classes[gid].get("seqs", []) if seq}
                for side, remove in sides(g).items():
                    piece = part(g, remove)
                    if libraries[side].nearest(piece, codes):
                        pieces.append((gid, side, remove, piece, codes))
            if not pieces:
                continue
            masks = renders([v[3] for v in pieces])
            for (gid, side, remove, piece, codes), source in zip(
                pieces, masks, strict=True
            ):
                found = libraries[side].match(piece, source, codes)
                if found:
                    yield {"gid": gid, "side": side, "remove": remove, **found}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--gids", nargs="+", type=int)
    args = p.parse_args()
    cv2.setNumThreads(1)
    version = signature(args)
    ids = screen_ids(Sources(args.proto).plan())
    if args.gids:
        if len(set(args.gids)) != len(args.gids) or not set(args.gids) <= set(ids):
            raise ValueError("Expected distinct generated MJ glyphs")
        ids = sorted(args.gids)
    if args.out.exists():
        raise ValueError("Use a fresh catalog")
    results = []
    for r in scan(args, ids):
        results.append(r)
        if not len(results) % 2000:
            print(len(results), r["gid"], flush=True)
    if version != signature(args):
        raise ValueError("Changed inputs while matching")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, {"version": version, "ids": ids, "matches": results})
    print("parts", len(results), Counter(r["side"] for r in results), flush=True)


if __name__ == "__main__":
    main()

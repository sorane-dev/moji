"""A seam must open a predicted bridge and must not move unrelated masters."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from . import gothic_seam as seam
    from . import gothic_unjoin as unjoin
    from .gothic_collection import apply_edits
    from .gothic_data import digest
    from .gothic_fit import compile_face
    from .gothic_quality import components, render
    from .gothic_repair import Entry, expanded
else:
    import gothic_seam as seam
    import gothic_unjoin as unjoin
    from gothic_collection import apply_edits
    from gothic_data import digest
    from gothic_fit import compile_face
    from gothic_quality import components, render
    from gothic_repair import Entry, expanded


def bridge():
    pen = TTGlyphPen(None)
    for ring in (
        [
            (30, 40),
            (80, 40),
            (80, 100),
            (120, 100),
            (120, 40),
            (165, 40),
            (165, 175),
            (120, 175),
            (120, 112),
            (80, 112),
            (80, 175),
            (30, 175),
        ],
        [(187, 40), (213, 40), (213, 175), (187, 175)],
    ):
        for j, (x, y) in enumerate(ring):
            (pen.lineTo if j else pen.moveTo)((x * 8, (226 - y) * 8))
        pen.closePath()
    glyph = pen.glyph()
    glyph.recalcBounds(None)
    ds = [None] * len(glyph.coordinates)
    ds[0] = (4, -7)
    ds[7] = (9, -2)
    ds[-1] = (3, 4)
    vs = [
        TupleVariation({"wght": a}, ds + [(0, 0)] * 4) for a in ((-1, -1, 0), (0, 1, 1))
    ]
    return Entry(glyph, vs, (2048, glyph.xMin))


class SeparationTests(unittest.TestCase):
    def test_opens_one_inner_bridge_with_registered_deltas(self):
        e = bridge()
        original = list(e.glyph.coordinates)
        base = render(compile_face([e.glyph]), 1)
        guide = base.copy()
        guide[98:114, 97:103] = 0
        labels, _ = components(guide, False)
        options = list(seam.propose(e, base, guide, labels, 1, 2))
        self.assertTrue(options)
        for entry, ring, _, _ in options:
            self.assertEqual(ring, 0)
            self.assertEqual(entry.glyph.numberOfContours, 3)
            self.assertEqual(list(entry.glyph.coordinates[-4:]), original[-4:])
            for v, w in zip(e.moves, entry.moves, strict=True):
                self.assertEqual(v.coordinates[-8:], w.coordinates[-8:])
                expected = expanded(e.glyph, v)[-4:]
                np.testing.assert_array_equal(expanded(entry.glyph, w)[-4:], expected)
            got = render(compile_face([entry.glyph]), 1)
            self.assertEqual(len(components(got, False)[1]), 3)
            self.assertEqual(len(components(got, True)[1]), 0)
            self.assertFalse(got[:, 100].any())
        self.assertEqual(list(e.glyph.coordinates), original)
        with self.assertRaisesRegex(ValueError, "distinct"):
            list(seam.propose(e, base, guide, labels, 1, 1))

    def test_trim_supported_tab_at_all_weights(self):
        points = np.array(
            [
                [65, 154],
                [62, 151],
                [62, -19],
                [45, -19],
                [45, 211],
                [62, 211],
                [62, 171],
                [62, 169],
                [65, 168],
            ],
            float,
        )
        tags = np.ones(len(points), np.uint8)
        tags[7] = 0
        shifts = np.zeros((2, len(points), 2))
        for turn in range(4):
            np.testing.assert_array_equal(
                seam.wall_indices(points, tags, shifts), np.arange(1, 7)
            )
            points = points[:, ::-1] * [-1, 1]
        # No widening an inward notch or removing a small stroke.
        for x in (59, 62, 70):
            changed = points.copy()
            changed[[0, 8], 0] = x
            self.assertIsNone(seam.wall_indices(changed, tags, shifts))
        shifts[0, [0, 8], 0] = -4 * 8
        self.assertIsNone(seam.wall_indices(points, tags, shifts))
        shifts.fill(0)
        shifts[1, 5, 0] = 2 * 8
        self.assertIsNone(seam.wall_indices(points, tags, shifts))
        shifts.fill(0)
        tags[6] = 0
        self.assertIsNone(seam.wall_indices(points, tags, shifts))

    def test_trim_retains_remote_contour_and_deltas(self):
        pen = TTGlyphPen(None)
        for ring in (
            [
                (65, 154),
                (62, 151),
                (62, -19),
                (45, -19),
                (45, 211),
                (62, 211),
                (62, 171),
                (62, 169),
                (65, 168),
            ],
            [(70, 164), (90, 164), (90, 130), (70, 130)],
            [(105, 180), (120, 180), (120, 145), (105, 145)],
        ):
            pen.moveTo(tuple(8 * v for v in ring[0]))
            for point in ring[1:]:
                pen.lineTo(tuple(8 * v for v in point))
            pen.closePath()
        g = pen.glyph()
        g.recalcBounds(None)
        count = len(g.flags)
        shifts = (
            [(8, 0)] * 9 + [(0, 0)] * 4 + [(1, 2), None, (2, 3), None] + [(0, 0)] * 4
        )
        moves = [
            TupleVariation({"wght": a}, shifts.copy()) for a in ((-1, -1, 0), (0, 1, 1))
        ]
        original = Entry(g, moves, (2048, g.xMin))
        result = seam.trim_tabs(original, 0)
        self.assertEqual(len(result.glyph.flags), count - 3)
        self.assertEqual(len(g.flags), count)
        self.assertEqual(list(result.glyph.coordinates[-8:]), list(g.coordinates[-8:]))
        for v in result.moves:
            self.assertEqual(v.coordinates[-12:], shifts[-12:])
        self.assertIsNone(seam.trim_tabs(original, 1))

    def test_trim_never_allows_a_change_in_component_membership(self):
        old = np.asarray([1, 2, 1, 3])
        self.assertTrue(unjoin.same_grouping(old, np.array([4, 2, 4, 1])))
        for new in ([1, 2, 2, 3], [1, 2, 1, 0], [1, 1, 1, 3], [1, 2, 3, 4], []):
            self.assertFalse(unjoin.same_grouping(old, np.asarray(new)))

    def test_a_switch_of_partner_or_an_indirect_split_is_not_allowed(self):
        baseline = np.array([1, 1, 1, 2])
        got = np.array([3, 1, 1, 2])
        self.assertTrue(unjoin.supported(baseline, got, [got, got]))
        self.assertFalse(unjoin.supported(baseline, got, [got, np.array([1, 2, 1, 3])]))
        self.assertFalse(unjoin.supported(baseline, np.array([2, 1, 1, 2]), [got, got]))
        self.assertFalse(unjoin.supported(baseline, np.array([0, 1, 1, 2]), [got, got]))
        self.assertFalse(unjoin.supported(baseline, got, [got, np.array([3, 0, 1, 2])]))

    def test_marginal_or_wavy_edits_are_rejected(self):
        a = np.zeros(7)
        b = a.copy()
        self.assertIsNone(unjoin.score(a, b, 0.0007))
        self.assertIsNotNone(unjoin.score(a, b, 0.002))
        b[3] = 0.011
        self.assertIsNone(unjoin.score(a, b, 0.03))

    def test_unverified_assembly_is_forbidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "corrected.ttf"
            sub.write_bytes(b"x")
            info = {
                "index": 0,
                "input": digest(sub),
                "subset": digest(sub),
                "placement": unjoin.PLACEMENT,
                "gids": [42],
            }
            (root / "edits.json").write_text(json.dumps(info))
            for kwargs in ({}, {"separated": [41]}, {"components": [42]}):
                with self.assertRaisesRegex(ValueError, "separation subset"):
                    apply_edits(None, root, 0, sub, **kwargs)

    def test_mismatched_registration(self):
        args = SimpleNamespace(guide="a", confirm="b")
        chunk = SimpleNamespace(gids=[1, 2])

        def read(folder, src):
            data = np.zeros((2, 256, 256), np.uint8)
            if folder == "a":
                data[1, 149, 41] = 255
            return [(chunk, {"src": data, "pred": data})]

        with (
            patch.object(unjoin.trials, "read", side_effect=read),
            self.assertRaisesRegex(ValueError, "order"),
        ):
            list(unjoin.batches(args, None, [1]))

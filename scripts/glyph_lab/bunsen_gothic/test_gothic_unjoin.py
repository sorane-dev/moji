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

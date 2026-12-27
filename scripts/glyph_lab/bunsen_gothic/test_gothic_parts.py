"""Component retrieval and assembly must preserve strokes, holes and weight deltas."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.TupleVariation import TupleVariation

if __package__:
    from . import gothic_parts as parts
    from . import gothic_splice as splice
    from .gothic_collection import apply_edits, realign
    from .gothic_composite import confirm
    from .gothic_data import digest
    from .gothic_inlay import PLACEMENT, check_body, placed_component
    from .gothic_part_bench import divide, eligible, register, support
    from .gothic_repair import Entry, expanded
    from .gothic_screen import WEIGHTS
    from .test_gothic_strokes import rounded
else:
    import gothic_parts as parts
    import gothic_splice as splice
    from gothic_collection import apply_edits, realign
    from gothic_composite import confirm
    from gothic_data import digest
    from gothic_inlay import PLACEMENT, check_body, placed_component
    from gothic_part_bench import divide, eligible, register, support
    from gothic_repair import Entry, expanded
    from gothic_screen import WEIGHTS
    from test_gothic_strokes import rounded


def two():
    pen = TTGlyphPen(None)
    for x in (160, 1224):
        pen.moveTo((x, 80))
        pen.lineTo((x, 1632))
        pen.lineTo((x + 504, 1632))
        pen.lineTo((x + 504, 80))
        pen.closePath()
    g = pen.glyph()
    g.recalcBounds(None)
    return g


def variable(g):
    d = [None] * len(g.coordinates)
    d[0] = (7, 9)
    d[2] = (32, -7)
    n = g.endPtsOfContours[0] + 1
    d[n] = (5, 9)
    d[n + 2] = (-4, -6)
    return Entry(
        g,
        [
            TupleVariation({"wght": k}, d + [(0, 0)] * 4)
            for k in [(-1, -1, 0), (0, 1, 1)]
        ],
        (2048, g.xMin),
    )


class ComponentTests(unittest.TestCase):
    def test_full_ring_extraction_and_exclusion(self):
        g = two()
        groups = parts.sides(g)
        self.assertEqual(groups, {"L": [0], "R": [1]})
        a, b = parts.part(g, [0]), parts.part(g, [0], other=True)
        self.assertEqual(list(a.coordinates), list(g.coordinates[:4]))
        self.assertEqual(list(b.coordinates), list(g.coordinates[4:]))
        self.assertEqual(parts.sides(a), {})
        for ids in ([], [0, 0], [2], [-1], [1, 0]):
            with self.assertRaises(ValueError):
                parts.part(g, ids)
        with self.assertRaises(ValueError):
            parts.part(g, [0, 1], other=True)
        g.endPtsOfContours[0] = 1
        self.assertEqual(parts.sides(g), {})

    def test_same_base_requires_actual_outline_and_no_self_retrieval(self):
        a = parts.part(two(), [0])
        item = parts.Template(1234, 55, "L", [0], [0], a, a)
        library = parts.Library([item])
        mask = library.sources[0]
        self.assertIsNone(library.match(a, mask, {1234}, exclude=1234))
        self.assertEqual(eligible(library.match(a, mask, {1234})), "variant")
        self.assertIsNone(eligible(library.match(a, mask, set())))
        other = np.roll(mask, 2, axis=1)
        self.assertIsNone(eligible(library.match(a, other, {1234})))
        self.assertIsNone(library.match(a, np.roll(mask, 8, axis=1), {1234}))

    def test_no_wrap_loss_or_filled_counter(self):
        a = np.zeros((64, 64), np.uint8)
        a[3:50, 1:36] = 255
        a[10:35, 12:26] = 0
        b = a.copy()
        b[:, 1:3] = 0
        b[:, 36:42] = np.pad(np.full((47, 6), 255, np.uint8), ((3, 14), (0, 0)))
        self.assertIsNone(parts.registration(a, b))
        b = a.copy()
        b[10:35, 12:26] = 255
        self.assertFalse(parts.compatible(a, b))
        self.assertFalse(parts.compatible(b, a))

    def test_keep_body_in_every_weight_and_its_own_prediction(self):
        g = two()
        region, core = parts.renders([parts.part(g, [k]) for k in (0, 1)])
        keep = divide(region, core)
        original = np.maximum(region, core)
        before = {w: original for w in WEIGHTS}
        after = {w: core for w in WEIGHTS}
        self.assertIsNone(check_body(core, region, original, before, after, keep))
        after[700] = core.copy()
        after[700][140:145, 160:162] = 0
        self.assertEqual(
            check_body(core, region, original, before, after, keep), "outside"
        )

    def test_registration_is_limited_to_unsupported_shared_side_donors(self):
        r = {
            "side": "L",
            "same_base": False,
            "iou": 0.96,
            "agreement": 0.88,
            "dx": 0,
            "dy": 0,
        }
        donor = np.zeros((64, 64), np.uint8)
        donor[18:50, 12:23] = 255
        raw = np.roll(donor, (-3, 4), axis=(0, 1))
        keep = np.zeros_like(raw, bool)
        keep[:, 32:] = True
        raw[12:47, 41:54] = 255
        self.assertEqual(register(raw, raw, keep, donor, r), (4, -3))
        self.assertEqual(register(raw, raw, keep, donor, {**r, "side": "R"}), (4, -3))
        for change in (
            {"side": "B"},
            {"side": "T"},
            {"same_base": True, "iou": 0.999},
            {"agreement": 0.82},
        ):
            self.assertIsNone(register(raw, raw, keep, donor, {**r, **change}))
        self.assertIsNone(register(raw, raw, keep, raw * (~keep), r))
        self.assertIsNone(register(raw, raw, keep, np.roll(donor, 10, 0), r))
        self.assertIsNone(register(raw, raw, keep, np.roll(donor, -12, 1), r))
        self.assertIsNone(register(raw, np.zeros_like(raw), keep, donor, r))
        damaged = donor.copy()
        damaged[21:33] = 0
        self.assertIsNone(register(raw, raw, keep, damaged, r))
        raw[21, 16] = 127
        with self.assertRaisesRegex(ValueError, "binary"):
            register(raw, raw, keep, donor, r)

    def test_translation_has_unmodified_deltas_and_inverted_truetype_y(self):
        donor = variable(two())
        r = {
            "side": "R",
            "same_base": False,
            "iou": 0.97,
            "agreement": 0.91,
            "sans": [1],
        }
        original = placed_component(donor, r, None)
        placed = placed_component(donor, r, (-4, 3))
        self.assertEqual(placed.moves, original.moves)
        self.assertEqual(
            placed.metrics, (original.metrics[0], original.metrics[1] - 32)
        )
        self.assertEqual(placed.glyph.flags, original.glyph.flags)
        np.testing.assert_array_equal(
            placed.glyph.coordinates, np.asarray(original.glyph.coordinates) - [32, 24]
        )
        confirm(donor, variable(two()), 1)
        for offset in ((6, 1), (-1, -6), (0, 0), (True, 0), (0, 1.5)):
            with self.assertRaises(ValueError):
                placed_component(donor, r, offset)
        with self.assertRaises(ValueError):
            placed_component(donor, {**r, "side": "T"}, (1, 1))

    def test_shared_part_support_never_uses_the_replacement_to_partition(self):
        region, body = parts.renders([parts.part(two(), [i]) for i in (0, 1)])
        original = np.maximum(region, body)
        keep = divide(region, body)
        distortion = region.copy()
        distortion[24:180, 37:70] = 0
        old = np.maximum(distortion, body)
        self.assertTrue(support(original, old, keep, region)["supported"])
        self.assertFalse(support(original, original, keep, distortion)["supported"])
        self.assertFalse(support(original, original, keep, body)["supported"])
        revised = region.copy()
        revised[:, 58:] = 0
        s = support(original, old, keep, revised)
        self.assertLess(s["raw_iou"], 0.85)
        self.assertGreater(s["raw_gain"], 0.02)
        self.assertTrue(s["supported"])

    def test_recombine_unchanged_quadratics_and_sparse_deltas(self):
        e = variable(rounded())
        first = splice.selection(e, [0])
        rest = splice.selection(e, [1])
        first.moves.reverse()
        result = splice.combine(first, rest)
        confirm(e, result, 1)
        result.moves[0].coordinates[0] = (9, 8)
        with self.assertRaises(ValueError):
            confirm(e, result, 1)
        with self.assertRaises(ValueError):
            splice.selection(e, [0, 1])

    def test_removing_iup_anchor_preserves_expanded_motion(self):
        e = variable(rounded())
        end = e.glyph.endPtsOfContours[0] + 1
        retained = [
            np.delete(np.arange(end), 2),
            np.arange(end, len(e.glyph.coordinates)),
        ]
        new = splice.retain(e, retained)
        for v, t in zip(new.moves, e.moves, strict=True):
            old = expanded(e.glyph, t)[np.concatenate(retained)]
            np.testing.assert_allclose(expanded(new.glyph, v), old, atol=0.5, rtol=0)
            self.assertEqual(v.coordinates[-8:], t.coordinates[-8:])
        with self.assertRaises(ValueError):
            splice.retain(e, [np.array([1, 3, 2])])

    def test_ungated_assembly_cannot_change_contour_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            f = folder / "corrected.ttf"
            f.write_bytes(b"invalid")
            (folder / "edits.json").write_text(
                json.dumps(
                    {
                        "input": digest(f),
                        "subset": digest(f),
                        "index": 0,
                        "placement": PLACEMENT,
                        "gids": [1],
                    }
                )
            )
            for ids in ((), (2,)):
                with self.assertRaisesRegex(ValueError, "Reconstruct"):
                    apply_edits(None, folder, 0, f, components=ids)
        a = two()
        b = two()
        b.numberOfContours += 1
        name = "mj01"
        font = {
            "head": SimpleNamespace(unitsPerEm=2048),
            "hmtx": {name: (2048, a.xMin)},
            "vmtx": {name: (2048, 240)},
        }
        with self.assertRaises(ValueError):
            realign(font, 0, name, a, b, (2048, b.xMin))
        b.xMin -= 56
        with self.assertRaises(ValueError):
            realign(font, 0, name, a, b, (2048, b.xMin), component=True)

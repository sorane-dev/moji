"""Small tests. The full TTC round trip is exercised by the build command."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pathops
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

import noto_ivs as ivs
import noto_parts as parts
from bunsen_gothic.proof_metrics import verify_geometry
from bunsen_gothic.static_proof import outline
from noto_bunsen import (
    audit,
    contacts,
    donors,
    geometry,
    gj_check,
    marks,
    plates,
    repertoire,
    spacing,
    static,
    strokes,
    supplements,
)
from noto_bunsen.contacts import audit as contact_audit
from noto_bunsen.contacts import checks as contact_checks
from noto_bunsen.contours import checks as contour_checks
from noto_bunsen.contours import outlines
from noto_bunsen.contours import recipes as contour_recipes
from noto_bunsen.harai import build as sweeps
from noto_bunsen.harai import curves, measure
from noto_bunsen.harai import parts as radicals
from noto_bunsen.harai.verify import verify_right_edge
from noto_bunsen.joins import checks, recipes, trim
from noto_bunsen.routes import TABLE_SHA
from noto_bunsen.spacing import audit as spacing_audit
from noto_bunsen.spacing import checks as spacing_checks
from noto_bunsen.spacing import screen
from noto_bunsen.strokes import checks as stroke_checks
from noto_bunsen.strokes import pixels


def square(x):
    pts = [(x, 0), (x, 100), (x + 100, 100), (x + 100, 0)]
    return [
        ("moveTo", (pts[0],)),
        *(("lineTo", (p,)) for p in pts[1:]),
        ("closePath", ()),
    ]


def box(left, top, right, bottom, *, reverse=False):
    corners = [(left, top), (left, bottom), (right, bottom), (right, top)]
    if reverse:
        corners.reverse()
    p = pathops.Path()
    p.moveTo(*corners[0])
    for xy in corners[1:]:
        p.lineTo(*xy)
    p.close()
    return p


class OutlineScreen(unittest.TestCase):
    def test_counter_with_ink_island_and_inner_counter(self):
        path = box(0, 0, 400, 400)
        path.addPath(box(50, 50, 350, 350, reverse=True))
        path.addPath(box(100, 100, 300, 300))
        path.addPath(box(150, 150, 250, 250, reverse=True))
        ref = outlines.regions(path)
        self.assertCountEqual([r.area for r in ref.ink], [70000, 30000])
        self.assertCountEqual([r.area for r in ref.counters], [50000, 10000])
        self.assertEqual(outlines.losses(ref, ref), (0, 0, 0))
        # Remove the island. Both white regions now fall in one large counter.
        ring = box(0, 0, 400, 400)
        ring.addPath(box(50, 50, 350, 350, reverse=True))
        self.assertEqual(outlines.losses(ref, outlines.regions(ring)), (1, 0, 1))
        solid = outlines.regions(box(0, 0, 400, 400))
        self.assertEqual(outlines.losses(ref, solid), (0, 2, 0))

    def test_overlap_outside_inner_ring_and_edge_contacts(self):
        ring = box(0, 0, 200, 200)
        ring.addPath(box(50, 50, 150, 150, reverse=True))
        (region,) = outlines.regions(ring).ink
        self.assertEqual(outlines.overlap(region, box(60, 60, 140, 140)), 0)
        self.assertEqual(outlines.overlap(region, box(200, 0, 250, 20)), 0)
        self.assertEqual(outlines.overlap(region, box(40, 50, 60, 100)), 500)

    def test_same_minimum_areas_and_overlap_ratios_as_at_256_px(self):
        pixel = outlines.EM / 256
        for white, area, share in ((False, 20, 19), (True, 25, 18)):
            for w in (area - 1, area):
                ref = [box(0, 0, w * pixel, pixel)]
                change = outlines.compare(ref, [], counters=white)
                self.assertEqual(change.lost, int(w == area))
            for width in (share - 1, share):
                result = outlines.compare(
                    [box(0, 0, 100, 100)], [box(0, 0, width, 100)], counters=white
                )
                self.assertEqual(result.lost, int(width < share))


class ContourProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edits = contour_recipes()
        cls.glyphs = [
            outline(SimpleNamespace(numberOfContours=1), row["drawing"])
            for row in cls.edits.values()
        ]

    def test_drawings_and_transects(self):
        self.assertEqual(len(self.edits), 19)
        for previous in (contacts, spacing, strokes):
            self.assertTrue(self.edits.keys().isdisjoint(previous.recipes()))
        self.assertLessEqual(contour_checks.DETAILS.keys(), self.edits.keys())
        self.assertLessEqual(contour_checks.BARS.keys(), self.edits.keys())
        font = geometry.tiny_face(self.glyphs)
        for gid, (label, row) in enumerate(self.edits.items(), 1):
            with self.subTest(label=label):
                self.assertEqual(gj_check.sample(label), "other")
                verify_geometry(self.glyphs[gid - 1])
                for size in (32, 36, 40, 48, 64, 96, 128, 256):
                    mask = contact_checks.render(
                        font, gid, size, baseline=round(0.88 * size)
                    )
                    contact_checks.check_details(
                        label, mask, label, contour_checks.DETAILS
                    )
                    self.assertEqual(
                        contact_checks.runs(mask, row["probes"]),
                        [p[2] for p in row["probes"]],
                    )

    def test_small_rasters_at_fractional_positions(self):
        font = geometry.tiny_face(self.glyphs)
        for gid, (label, row) in enumerate(self.edits.items(), 1):
            reference = screen.reference_for(font, gid, label, row)
            for phase in ((0, 0), (23, 47)):
                contact_checks.offset((font,), phase)
                for size in (24, 32, 64):
                    with self.subTest(label=label, phase=phase, size=size):
                        mask = contact_checks.render(
                            font, gid, size, pad=screen.PAD, baseline=round(0.88 * size)
                        )
                        self.assertTrue(
                            screen.corresponds(reference, mask, size, phase)
                        )
                        contour_checks.check_bars(label, mask, size, phase)

    def test_pair_distinguished_by_gap_above_last_bar(self):
        # Identical upper halves. A break in both legs changes 且 to 日 above 一.
        a, b = "GJ005242", "GJ005243"
        self.assertEqual(self.edits[a]["drawing"][:6], self.edits[b]["drawing"][:6])
        font = geometry.tiny_face(self.glyphs)
        phase = (48, 16)
        contact_checks.offset((font,), phase)
        for actual, other in ((a, b), (b, a)):
            gid = list(self.edits).index(actual) + 1
            mask = contact_checks.render(font, gid, 24, pad=screen.PAD, baseline=21)
            contour_checks.check_bars(actual, mask, 24, phase)
            with self.assertRaisesRegex(ValueError, "Wrong stroke count"):
                contour_checks.check_bars(other, mask, 24, phase)

    def test_missing_short_stroke_in_dense_column(self):
        font = geometry.tiny_face(self.glyphs)
        label = "GJ006155"
        gid = list(self.edits).index(label) + 1
        phase = (35, 19)
        contact_checks.offset((font,), phase)
        mask = contact_checks.render(font, gid, 32, pad=screen.PAD, baseline=28)
        contour_checks.check_bars(label, mask, 32, phase)
        xs, ys = screen.grid(32, phase, 1)
        mask[np.ix_((ys >= 500) & (ys <= 800), (xs >= 215) & (xs < 275))] = 0
        with self.assertRaisesRegex(ValueError, "Wrong stroke count"):
            contour_checks.check_bars(label, mask, 32, phase)


class StrokeProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edits = strokes.recipes()
        cls.glyphs = [
            outline(SimpleNamespace(numberOfContours=1), row["drawing"])
            for row in cls.edits.values()
        ]

    def test_reviewed_drawings(self):
        self.assertEqual(len(self.edits), 33)
        self.assertTrue(self.edits.keys().isdisjoint(contacts.recipes()))
        self.assertTrue(self.edits.keys().isdisjoint(spacing.recipes()))
        self.assertLessEqual(stroke_checks.DETAILS.keys(), self.edits.keys())
        font = geometry.tiny_face(self.glyphs)
        for gid, (label, row) in enumerate(self.edits.items(), 1):
            with self.subTest(label=label):
                self.assertEqual(gj_check.sample(label), "other")
                verify_geometry(self.glyphs[gid - 1])
                first = 28 if label == stroke_checks.CAR else 24
                for size in (first, 32, 64, 128, 256):
                    image = contact_checks.render(
                        font, gid, size, pad=screen.PAD, baseline=round(0.88 * size)
                    )
                    self.assertEqual(sweeps.components(image), row["regions"])
                    stroke_checks.check_anchor(label, image, size, (0, 0))
                    if size >= 32:
                        mask = image[screen.PAD : -screen.PAD, screen.PAD : -screen.PAD]
                        contact_checks.check_details(
                            label, mask, label, stroke_checks.DETAILS
                        )
                        self.assertEqual(
                            contact_checks.runs(mask, row["probes"]),
                            [p[2] for p in row["probes"]],
                        )

    def test_missing_horizontal_and_protrusion_detected_after_translation(self):
        font = geometry.tiny_face(self.glyphs[:2])
        phase = (48, 32)
        contact_checks.offset((font,), phase)
        xs, ys = screen.grid(256, phase, 1)
        for gid, label in enumerate(strokes.ANCHORS, 1):
            image = contact_checks.render(font, gid, 256, pad=screen.PAD, baseline=225)
            stroke_checks.check_anchor(label, image, 256, phase)
            if label == stroke_checks.CAR:
                tip = np.ix_((ys >= 433) & (ys < 440), (xs >= 510) & (xs < 540))
                image[tip] = 48
                with self.assertRaisesRegex(ValueError, "Uneven coverage"):
                    stroke_checks.check_anchor(label, image, 256, phase)
                image[tip] = 255
                error = "Uneven stem"
            else:
                image[np.ix_((ys >= 190) & (ys < 252), (xs >= 300) & (xs < 345))] = 0
                error = "Wrong stroke count"
            with self.assertRaisesRegex(ValueError, error):
                stroke_checks.check_anchor(label, image, 256, phase)

    def test_pixel_sheet_has_one_unscaled_mask_per_face_size_and_position(self):
        faces = [geometry.tiny_face([g]) for g in self.glyphs[:3]]
        sheet = pixels.specimen(faces, 65)
        self.assertEqual(sheet.shape, (1728, 576))
        for i, face in enumerate(faces):
            # Third horizontal shift, second vertical shift, third size (24 px).
            contact_checks.offset((face,), (32, 16))
            raw = contact_checks.render(face, 1, 24, pad=4, baseline=21)
            x, y = (6 + i) * 48, 9 * 48
            np.testing.assert_array_equal(sheet[y : y + 32, x : x + 32], 255 - raw)


class StrokeSpacing(unittest.TestCase):
    def test_reviewed_drawings_and_unchanged_probes(self):
        edits = spacing.recipes()
        before = contacts.recipes()
        self.assertEqual(len(edits.keys() - before.keys()), 55)
        self.assertEqual(len(edits.keys() & before.keys()), 58)
        self.assertEqual(sum(e["priority"] for e in edits.values()), 20)
        self.assertLessEqual(
            spacing_checks.DETAILS.keys(), edits.keys() | before.keys()
        )
        self.assertEqual(spacing_audit.score(-3, 2), 5)
        self.assertFalse(contact_audit.large_change(-3, 2))
        glyphs = [
            outline(SimpleNamespace(numberOfContours=1), entry["drawing"])
            for entry in edits.values()
        ]
        font = geometry.tiny_face(glyphs)
        for gid, (label, row) in enumerate(edits.items(), 1):
            with self.subTest(label=label):
                self.assertEqual(gj_check.sample(label), "other")
                verify_geometry(glyphs[gid - 1])
                if label in before:
                    self.assertNotEqual(row["drawing"], before[label]["drawing"])
                    self.assertEqual(row["probes"], before[label]["probes"])
                for size in (24, 32, 96, 256):
                    # Ink touching a side of the em can partition the exterior.
                    img = contact_checks.render(
                        font, gid, size, pad=screen.PAD, baseline=round(0.88 * size)
                    )
                    self.assertEqual(sweeps.components(img), row["regions"])
                    mask = img[screen.PAD : -screen.PAD, screen.PAD : -screen.PAD]
                    if size >= 32:
                        contact_checks.check_details(
                            label, mask, label, spacing_checks.DETAILS
                        )
                        self.assertEqual(
                            contact_checks.runs(mask, row["probes"]),
                            [p[2] for p in row["probes"]],
                        )

    def test_a_missing_bar_or_shortened_stem_fails_the_partial_probe(self):
        for label, bounds in [
            ("GJ000792", (369, 411, 105, 800)),
            ("GJ008195", (440, 480, 255, 459)),
            ("GJ002678", (679, 786, 684, 741)),
        ]:
            mask = np.zeros((1000, 1000), dtype=np.uint8)
            with self.assertRaisesRegex(ValueError, "Run count"):
                contact_checks.check_details(label, mask, label, spacing_checks.DETAILS)
            top, bottom, left, right = bounds
            mask[top:bottom, left:right] = 255
            contact_checks.check_details(label, mask, label, spacing_checks.DETAILS)

    def test_faint_crossbar_can_survive_the_region_check(self):
        image = np.zeros((24, 24), dtype=np.uint8)
        image[4:14, 9] = 255
        image[13, 9:23] = 128
        mask = np.pad(image, screen.PAD)
        screen.check_bar(mask, 24, (0, 0))
        mask[:, 20:] = np.minimum(mask[:, 20:], 127)
        self.assertEqual(sweeps.components(mask), (1, 0))
        with self.assertRaisesRegex(ValueError, "Faint horizontal"):
            screen.check_bar(mask, 24, (0, 0))

    def test_grid_compensates_for_freetype_offset_and_vertical_origin(self):
        x, y = screen.grid(50, (32, 32), 1)
        self.assertEqual((x[14], y[14]), (200, 220))
        x, y = screen.grid(24, (0, 0), 1)
        self.assertEqual((x[4], y[4]), (20, 25))

    def test_join_and_split_can_leave_counts_unchanged(self):
        original = np.zeros((50, 50), dtype=np.uint8)
        original[10:20, 10:20] = 255
        original[10:20, 30:40] = 255
        changed = original.copy()
        changed[12:18, 20:30] = 255
        changed[30:33, 17:20] = 255
        for invert in (0, 255):
            # Test black dots, then white counters in a black rectangle.
            old, new = original ^ invert, changed ^ invert
            if invert:
                old[:2] = old[-2:] = old[:, :2] = old[:, -2:] = 0
                new[:2] = new[-2:] = new[:, :2] = new[:, -2:] = 0
            high = old.repeat(20, axis=0).repeat(20, axis=1)
            reference = tuple(screen.regions(high))
            self.assertEqual(sweeps.components(new), sweeps.components(old))
            self.assertTrue(
                screen.corresponds(reference, np.pad(old, screen.PAD), 50, (0, 0))
            )
            self.assertFalse(
                screen.corresponds(reference, np.pad(new, screen.PAD), 50, (0, 0))
            )

    def test_overlap_must_be_unambiguous_in_both_directions(self):
        self.assertTrue(screen.one_to_one(np.array([[0, 8], [9, 0]])))
        for hit in ([[3, 1], [5, 7]], [[5, 5], [1, 8]], [[1, 0], [0, 0]]):
            self.assertFalse(screen.one_to_one(np.array(hit)))


class StrokeContacts(unittest.TestCase):
    def test_reviewed_contacts(self):
        edits = contacts.recipes()
        self.assertEqual(len(edits), 61)
        self.assertEqual(sum(e["priority"] for e in edits.values()), 39)
        self.assertLessEqual(contact_checks.DETAILS.keys(), edits.keys())
        self.assertEqual(len(edits.keys() & recipes().keys()), 12)
        for label, row in edits.items():
            with self.subTest(label=label):
                self.assertEqual(gj_check.sample(label), "other")
                self.assertEqual(len(row["probes"]), 3)
                glyph = outline(SimpleNamespace(numberOfContours=1), row["drawing"])
                verify_geometry(glyph)

    def test_saved_drawings_at_text_and_proof_sizes(self):
        edits = contacts.recipes()
        font = geometry.tiny_face(
            [
                outline(SimpleNamespace(numberOfContours=1), row["drawing"])
                for row in edits.values()
            ]
        )
        for gid, (label, entry) in enumerate(edits.items(), 1):
            for size in (27, 40, 256):
                mask = contact_checks.render(
                    font, gid, size, baseline=round(0.88 * size)
                )
                self.assertEqual(sweeps.components(mask), entry["regions"], label)
                if size >= 40:
                    contact_checks.check_details(label, mask, label)
                    self.assertEqual(
                        contact_checks.runs(mask, entry["probes"]),
                        [n for _, _, n in entry["probes"]],
                        label,
                    )

    def test_selection_is_independent_of_existing_warnings(self):
        def row(label, ink, white, sample="other", warning="0"):
            return {
                "id": label,
                "sample": sample,
                "ink_delta": str(ink),
                "counter_delta": str(white),
                "ink_lost": warning,
                "counter_lost": "0",
                "counter_merged": "0",
            }

        rows = [
            row("a", -5, 0),
            row("b", 0, 4, warning="1"),
            row("c", -4, 3),
            row("d", -9, 9, sample="visual"),
        ]
        self.assertEqual(set(contact_audit.candidates(rows)), {"a", "b"})
        self.assertFalse(contact_audit.priority(None, None, rows[1]))

    def test_both_axes_and_partial_strokes(self):
        mask = np.zeros((1000, 1000), dtype=np.uint8)
        mask[180:225, 300:800] = 255
        mask[300:345, 300:800] = 255
        self.assertEqual(
            contact_checks.runs(mask, [("x", 441, 2), ("y", 198, 1)]), [2, 1]
        )
        for label in ("GJ000355", "GJ000495"):
            # A diagonal reaching only the crossing below the tip must fail.
            mask.fill(0)
            mask[710:750, 450:590] = 255
            with self.assertRaisesRegex(ValueError, "x="):
                contact_checks.check_details(label, mask, label)
            mask[653:674, 490:540] = 255
            contact_checks.check_details(label, mask, label)

    def test_short_right_strokes_must_reach_below_the_fork(self):
        label = "GJ008604"
        mask = np.zeros((1000, 1000), dtype=np.uint8)
        for x in (150, 300):
            mask[220:265, x : x + 35] = 255
            mask[405:473, x : x + 35] = 255
            mask[435:469, x + 74 : x + 110] = 255
        contact_checks.check_details(label, mask, label)
        mask[447:468, 210:265] = 0
        with self.assertRaisesRegex(ValueError, "y=451"):
            contact_checks.check_details(label, mask, label)

    def test_grass_radical_and_seven_bars(self):
        mask = np.zeros((1000, 1000), dtype=np.uint8)
        for y in range(190, 660, 70):
            mask[y : y + 27, 290:790] = 255
        label = "GJ007422"
        contact_checks.check_details(label, mask, label)
        mask[80:114, 350:481] = 255
        with self.assertRaisesRegex(ValueError, "x=445"):
            contact_checks.check_details(label, mask, label)
        mask[:220] = 0
        with self.assertRaisesRegex(ValueError, "x=413"):
            contact_checks.check_details(label, mask, label)


class StrokeJoins(unittest.TestCase):
    ridge = "0,500 200,500 200,540 420,540 420,500 700,500 700,0 0,0"

    def test_reviewed_edits_and_probes(self):
        table = recipes()
        drawings = {k: e["drawing"] for k, e in table.items() if e["drawing"]}
        self.assertEqual(list(table)[:2], ["GJ000255", "GJ000407"])
        self.assertEqual(len({e["cp"] for e in table.values()}), 170)
        self.assertEqual(sum(len(e["ends"]) for e in table.values()), 284)
        self.assertEqual(drawings.keys(), checks.PROBES.keys())
        self.assertEqual(len(drawings), 9)
        for label, contours in drawings.items():
            if label == "GJ000407":
                self.assertEqual(
                    [i for i in contours if isinstance(i, int)], list(range(1, 7))
                )
            else:
                verify_geometry(outline(SimpleNamespace(numberOfContours=1), contours))

    def test_trim_only_the_reviewed_step_across_the_contour_start(self):
        expected = {(0, 0), (0, 500), (700, 500), (700, 0)}
        left = "-300,300 -200,300 -200,0 -300,0"
        knots = self.ridge.split()
        for offset in range(len(knots)):
            path = " ".join(knots[offset:] + knots[:offset])
            g = outline(SimpleNamespace(numberOfContours=1), [left, path])
            new = trim(g, [4 + (3 - offset) % len(knots)])
            verify_geometry(new)
            self.assertEqual(g.endPtsOfContours, [3, 11])
            self.assertEqual(new.endPtsOfContours, [3, 7])
            self.assertEqual(list(new.coordinates[:4]), list(g.coordinates[:4]))
            self.assertEqual(set(new.coordinates[4:]), expected)

    def test_refuse_tall_stems_notches_curves_and_repeated_indices(self):
        for path, ends in [
            (self.ridge.replace("540", "740"), [3]),
            (self.ridge.replace("540", "460"), [3]),
            (self.ridge.replace("420,540", "~420,540"), [3]),
            (self.ridge, [3, 3]),
            (self.ridge, [8]),
        ]:
            g = outline(SimpleNamespace(numberOfContours=1), [path])
            with self.assertRaises(ValueError):
                trim(g, ends)

    def test_vertical_probes_distinguish_stroke_loss_from_a_protruding_stem(self):
        mask = np.zeros((1000, 1000), dtype=np.uint8)
        self.assertFalse(checks.flush(mask))
        mask[450:470, 300:720] = 255
        mask[550:570, 300:720] = 255
        self.assertTrue(checks.flush(mask))
        self.assertEqual(checks.count(mask, 380, 430, 600), 2)
        mask[440:560, 500:540] = 255
        self.assertFalse(checks.flush(mask))
        self.assertEqual(checks.count(mask, 524, 440, 600), 1)
        mask[450:470, 300:400] = 0
        self.assertEqual(checks.count(mask, 380, 430, 600), 1)

    def test_missing_bar_control_includes_the_previous_bend(self):
        old = np.zeros((1000, 1000), dtype=np.uint8)
        for y in [135, 270, 350, 440]:
            old[y : y + 30, 321] = 255
        old[365:415, 784] = 255
        old[525:575, 784] = 255
        checks.check_original_defect("GJ000255", old)
        old[428:463, 784] = 255
        with self.assertRaisesRegex(ValueError, "x=784"):
            checks.check_original_defect("GJ000255", old)


class Sweeps(unittest.TestCase):
    @staticmethod
    def wedge(length=1.55, inward=0.8 - 0.6j, neighbor=False):
        pen = TTGlyphPen(None)

        def ring(points):
            for i, z in enumerate(points):
                p = 250 + 700j + inward * z * 64
                x = round(static.SCALE * p.real)
                y = round(static.SCALE * (880 - p.imag))
                (pen.lineTo if i else pen.moveTo)((x, y))
            pen.closePath()

        ring([0, length - 0.5j, 7 - 0.5j, 7 + 0.5j, length + 0.5j])
        if neighbor:
            ring([-0.4 - 0.65j, 1.4 - 0.65j, 1.4 - 0.48j, -0.4 - 0.48j])
        return pen.glyph()

    def test_long_taper_becomes_a_broad_cut(self):
        g = self.wedge()
        verify_geometry(g)
        (end,) = measure.profiles(g, 64)
        self.assertTrue(end.tapered())
        self.assertLess(end.widths[5], 0.55)
        fixed, tips = curves.recut(g, [end])
        verify_geometry(fixed)
        self.assertEqual(tips, [(250, 700)])
        (new,) = measure.profiles(fixed, 64)
        self.assertFalse(new.tapered())
        self.assertGreater(new.widths[5], 0.9)
        self.assertTrue(set(g.coordinates[2:4]).issubset(set(fixed.coordinates)))

    def test_keep_an_oblique_cut_and_the_other_direction(self):
        for g in [self.wedge(length=0.28), self.wedge(inward=-0.8 - 0.6j)]:
            self.assertFalse(any(e.tapered() for e in measure.profiles(g, 64)))
        with self.assertRaisesRegex(ValueError, "Invalid sweep"):
            measure.profiles(self.wedge(), 0)

    def test_no_room_for_a_wider_terminal(self):
        g = self.wedge(neighbor=True)
        verify_geometry(g)
        (end,) = measure.profiles(g, 64)
        self.assertTrue(end.tapered())
        original, tips = curves.recut(g, [end])
        self.assertEqual(tips, [])
        self.assertIs(original, g)

    def test_screen_small_counters_and_disconnected_strokes(self):
        a = np.zeros((10, 10), dtype="uint8")
        a[2:8, 2:8] = 255
        b = a.copy()
        a[3:7, 3:7] = 0
        self.assertEqual(sweeps.components(a), (1, 1))
        self.assertEqual(sweeps.components(b), (1, 0))
        for old, new, rejected in [(a, b, 16), (b, a, 0)]:

            def render(face, gid, size, new=new, old=old, **kwargs):
                return new if face and size == 16 else old

            with patch.object(sweeps, "render", render):
                self.assertEqual(sweeps.screen(False, 1, True, 2)[0], rejected)
        b[4:6, :] = 0
        self.assertEqual(sweeps.components(b), (2, 0))
        with patch.object(sweeps, "render", side_effect=[a, b]):
            self.assertEqual(sweeps.screen(False, 1, True, 2)[0], 256)

    def test_approved_radicals_and_kanji_only(self):
        recipes = radicals.recipes()
        self.assertEqual({r["donor"] for r in recipes.values()}, set(radicals.LEFT))
        self.assertTrue(all(gj_check.sample(k) == "other" for k in recipes))
        self.assertTrue(sweeps.ideograph("U+20000 U+E0100"))
        self.assertFalse(sweeps.ideograph("U+1B002"))


class Parts(unittest.TestCase):
    def test_do_not_reuse_slots_from_an_unverified_font(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "NotoSansCJK-Regular.ttc").write_bytes(b"wrong version")
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                parts.original(root, "Sans")

    def test_plan(self):
        self.assertFalse(parts.CONTROLS.keys() & parts.ADDITIONS.keys())
        for style, plan in parts.PARTS.items():
            self.assertEqual(set(plan), set(parts.ADDITIONS | parts.CONTROLS))
            for c, source in (parts.ADDITIONS | parts.CONTROLS).items():
                self.assertEqual(len({c, *source}), 3)
                left, right = plan[c]
                for rings, _dx in (left, right):
                    self.assertEqual(len(rings), len(set(rings)))
            for x in (250, 455, 730):
                self.assertEqual(
                    parts.spacing(style, x + 40, 0) - parts.spacing(style, x, 0), 40
                )

    def test_recomposing_uses_only_whole_contours(self):
        with patch.object(
            parts,
            "contours",
            side_effect=[[square(41), square(55)], [square(650), square(850)]],
        ):
            a, b = parts.assemble(None, "Sans", "𠮧")
        self.assertEqual(a, square(80) + square(94))
        self.assertEqual(b, square(617) + square(817))

    def test_collision_is_an_error(self):
        with (
            patch.object(
                parts,
                "contours",
                side_effect=[[square(41), square(220)], [square(139), square(840)]],
            ),
            self.assertRaisesRegex(ValueError, "Joined components"),
        ):
            parts.assemble(None, "Sans", "𠮧")

    def test_explicit_and_default_variations(self):
        t = SimpleNamespace(format=14, uvsDict={917760: [(65, None), (66, "extra")]})
        f = {"cmap": SimpleNamespace(tables=[t])}

        class Font(dict):
            def getBestCmap(self):
                return {65: "default", 66: "other"}

        self.assertEqual(
            parts.unicode_map(Font(f)), {(65, 917760): "default", (66, 917760): "extra"}
        )


class Aliases(unittest.TestCase):
    def setUp(self):
        self.m = (0x8FBB, 0xE0102)
        self.a = (0x8FBB, 0xE0100)
        self.mj = {self.m: "jmj-025760"}
        self.aj = {self.a: "aj1-03056"}
        self.src = {self.a: "cid00001"}
        self.refs = dict.fromkeys(
            ["jmj-025760", "aj1-03056", ivs.key(self.m), ivs.key(self.a)],
            "99:0:0:0:0:200:200:g",
        )
        self.refs["g"] = "1:0:0:0:0:20:20"

    def match(self):
        return ivs.match(self.mj, self.aj, self.refs, self.src)

    def test_must_use_all_four_keys(self):
        self.assertEqual(self.match(), {self.m: (self.a, "g", "cid00001")})
        self.refs.pop(ivs.key(self.m))
        self.assertFalse(self.match())

    def test_body_similarity_is_not_an_alias(self):
        self.refs["aj1-03056"] = self.refs["g"]
        self.assertFalse(self.match())

    def test_identity_links_only(self):
        self.refs["aj1-03056"] = "99:0:0:0:0:198:200:g"
        self.assertFalse(self.match())

    def test_ambiguous_aliases_are_excluded(self):
        second = (self.m[0], self.m[1] + 1)
        self.mj[second] = "jmj-025761"
        for key in [self.mj[second], ivs.key(second)]:
            self.refs[key] = self.refs[ivs.key(self.m)]
        self.assertFalse(self.match())

    def test_skip_existing_or_unmapped(self):
        self.src[self.m] = "existing"
        self.assertFalse(self.match())
        self.src.clear()
        self.assertFalse(self.match())

    def test_cycles_fail_closed(self):
        self.refs["g"] = "99:0:0:0:0:200:200:g"
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.match()


class Repertoire(unittest.TestCase):
    def test_group_identity_is_independent_of_gids_and_input_order(self):
        a = {(33,): "base", (33, 0xE0101): "base", (33, 0xE0102): "alt"}
        b = {(33, 0xE0102): 1, (33, 0xE0101): 2, (33,): 2}
        repertoire.equivalent(a, b)
        self.assertEqual(repertoire.fingerprint(a), repertoire.fingerprint(b))
        for altered in (
            b | {(33,): 3},
            b | {(33, 0xE0102): 2},
            b | {(34,): 1},
            {(33,): 2},
        ):
            with self.assertRaises(ValueError):
                repertoire.equivalent(a, altered)
            self.assertNotEqual(
                repertoire.fingerprint(a), repertoire.fingerprint(altered)
            )

    def test_duplicate_pair_not_silently_overwritten(self):
        row = b'{"ucs1":"U+31F7","ucs2":"U+309A","pup":"U+100242"}'
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            repertoire.read_pairs(b'{"combining_pup":[' + row + b"," + row + b"]}")

    def test_bad_pup_range_rejected(self):
        with self.assertRaisesRegex(ValueError, "PUP range"):
            repertoire.read_pairs(b'{"combining_pup":[]}')

    def test_rotation_cycles(self):
        ch = "←↑→↓⇦⇧⇨⇩─│━┃┌┐┘└┏┓┛┗├┬┤┴┝┰┥┸┠┯┨┷┣┳┫┻┿╂"
        r = static.rotations({ord(c): c for c in ch})
        self.assertEqual((r["←"], r["┘"], r["─"]), ("↑", "└", "│"))
        for c in ch:
            self.assertEqual(r[r[r[r[c]]]], c)

    def test_simple_slot_requires_unique_plain_key_and_no_jp90(self):
        t = SimpleNamespace(
            FeatureList=SimpleNamespace(
                FeatureRecord=[
                    SimpleNamespace(
                        FeatureTag="jp90", Feature=SimpleNamespace(LookupListIndex=[0])
                    )
                ]
            ),
            LookupList=SimpleNamespace(
                Lookup=[SimpleNamespace(SubTable=[SimpleNamespace(mapping={"x": "y"})])]
            ),
        )
        font = {"GSUB": SimpleNamespace(table=t)}
        target = {
            (1,): "a",
            (2,): "x",
            (3,): "y",
            (4,): "default",
            (4, 0xE0101): "b",
            (5,): "c",
            (6,): "c",
        }
        self.assertEqual(donors.simple_slots(font, target), {1: "a"})

    def test_reject_fake_archives(self):
        with tempfile.TemporaryDirectory() as path:
            p = Path(path)
            (p / "BunsenKAGEGothic-v0.14.0.zip").write_bytes(b"fake")
            with self.assertRaisesRegex(ValueError, "Expected OFL"):
                repertoire.Baseline(p, "Sans")

    def test_approved_data_pinned_and_scoped(self):
        loc = Path(donors.__file__).parent
        self.assertEqual(parts.sha(loc / "aliases.tsv"), TABLE_SHA)
        counts = {"Sans": 487, "Serif": 547}
        for style, count in counts.items():
            recipes = donors.recipes(style)
            self.assertEqual(len(recipes), count)
            self.assertFalse(set(recipes) & set(map(ord, parts.ADDITIONS)))
            for cp, plan in recipes.items():
                self.assertEqual(len({cp, plan[0][0], plan[1][0]}), 3)
                self.assertEqual(plan[0][2:4], tuple(-v for v in plan[1][2:4]))
                for _, ids, dx, dy in plan:
                    self.assertEqual(tuple(sorted(set(ids))), ids)
                    self.assertTrue(ids and min(ids) >= 0)
                    self.assertFalse(dx and dy)

    def test_translated_contours_are_not_scaled_or_reused(self):
        a = donors.cut([square(3), square(21)], (1,), 14, -2)
        self.assertEqual(a[0], ("moveTo", ((35, -2),)))
        self.assertEqual(a[-1], ("closePath", ()))
        for ids in ((), (-1,), (2,), (1, 1), (1, 0)):
            with self.assertRaises(ValueError):
                donors.cut([square(3), square(21)], ids, 1, 0)
        donor = donors.join([a, square(400)])
        self.assertEqual(donor.numberOfContours, 2)
        with self.assertRaisesRegex(ValueError, "collision"):
            donors.join([a, square(90)])

    def test_horizontal_inner_stroke_of_20bad(self):
        # Ensure only the horizontal stroke comes from the alternate.
        glyph = SimpleNamespace(
            draw=lambda pen: parts.replayRecording(square(521), pen)
        )
        font = SimpleNamespace(getGlyphSet=lambda: {"other": glyph})
        with (
            patch.object(
                parts, "unicode_map", return_value={(ord("的"), 0xE0101): "other"}
            ),
            patch.object(
                parts,
                "contours",
                side_effect=[
                    [square(0), square(60), square(73)],
                    [square(100), square(100), square(100), square(100), square(776)],
                ],
            ),
        ):
            _, right = parts.assemble(font, "Sans", "𠮭")
        self.assertEqual(right, square(527) + square(782))


class Geometry(unittest.TestCase):
    @staticmethod
    def glyph(*rings):
        p = TTGlyphPen(None)
        for points in rings:
            p.moveTo(points[0])
            for v in points[1:]:
                p.lineTo(v)
            p.closePath()
        g = p.glyph()
        g.recalcBounds(None)
        return g

    def test_recalculate_right_overhang_without_relaxing_the_advance(self):
        def face(right):
            builder = FontBuilder(4096, isTTF=True)
            builder.setupGlyphOrder([".notdef", "one"])
            builder.setupGlyf(
                {
                    ".notdef": TTGlyphPen(None).glyph(),
                    "one": self.glyph([(50, 0), (50, 100), (right, 100), (right, 0)]),
                }
            )
            builder.setupHorizontalMetrics({".notdef": (4096, 0), "one": (4096, 50)})
            builder.setupHorizontalHeader()
            font = builder.font
            font["hhea"].recalc(font)
            font["head"].xMax = right
            return font

        old, new = face(4293), face(4251)
        verify_right_edge(old, new)
        new["hhea"].minRightSideBearing = -197
        with self.assertRaisesRegex(ValueError, "hhea"):
            verify_right_edge(old, new)
        new["hmtx"]["one"] = (4300, 50)
        new["hhea"].recalc(new)
        with self.assertRaisesRegex(ValueError, "hhea"):
            verify_right_edge(old, new)

    def test_sheet_positions_composites_at_their_own_side_bearing(self):
        fb = FontBuilder(4096, isTTF=True)
        fb.setupGlyphOrder([".notdef", "piece", "assembled"])
        piece = self.glyph([(100, 0), (100, 500), (200, 500), (200, 0)])
        composite = TTGlyphPen({"piece": piece})
        composite.addComponent("piece", (1, 0, 0, 1, 420, 0))
        fb.setupGlyf(
            {
                ".notdef": TTGlyphPen(None).glyph(),
                "piece": piece,
                "assembled": composite.glyph(),
            }
        )
        fb.setupHorizontalMetrics(
            {".notdef": (4096, 0), "piece": (4096, 170), "assembled": (4096, 708)}
        )
        glyphs = fb.font.getGlyphSet()
        for name, left in [("piece", 170), ("assembled", 708)]:
            d, width = plates.path(glyphs, fb.font["glyf"], name)
            self.assertEqual(width, 4096)
            self.assertTrue(d.startswith(f"M{left} 0"), d)

    def test_outer_and_inner_winding_without_displaced_vertices(self):
        shell = [(100, 0), (3000, 0), (3000, 3400), (100, 3400)]
        counter = [(500, 500), (500, 2200), (2100, 2200), (2100, 500)]
        g = self.glyph(shell, counter)
        old = list(g.coordinates)
        with self.assertRaisesRegex(ValueError, "winding"):
            verify_geometry(g)
        corrected, ratio = geometry.repair(g, True)
        self.assertEqual(list(g.coordinates), old)
        self.assertCountEqual(corrected.coordinates, old)
        verify_geometry(corrected)
        self.assertGreaterEqual(ratio, 0.998)

    def test_tangent_can_be_resolved_without_losing_ink(self):
        g = self.glyph(
            [(250, 250), (250, 1000), (3600, 1000), (3600, 250)],
            [(1700, 1000), (1200, 3300), (2200, 3300)],
        )
        old = list(g.coordinates)
        with self.assertRaisesRegex(ValueError, "Intersection"):
            verify_geometry(g)
        corrected, score = geometry.repair(g, False)
        verify_geometry(corrected)
        self.assertEqual(list(g.coordinates), old)
        self.assertGreaterEqual(score, 0.998)

    def test_lost_stroke_fails_similarity(self):
        stem = [(200, 0), (200, 3100), (800, 3100), (800, 0)]
        g = self.glyph(stem, [(2350, 0), (2350, 880), (2420, 880), (2420, 0)])
        self.assertEqual(geometry.similarity(g, self.glyph(stem)), 0)


class SpecialInputs(unittest.TestCase):
    def test_archaic_ye_is_assigned_only_by_name(self):
        glyphs = {cp: f"uni{cp:x}" for cp in range(0x1B002, 0x1B11F)}
        sans = SimpleNamespace(
            getBestCmap=lambda: glyphs, getGlyphOrder=lambda: [supplements.YE_NAME]
        )
        out = supplements.kana_map(sans, "Sans")
        self.assertNotIn(0x1B001, glyphs)
        self.assertEqual(out[0x1B001], "archaicYehiragana")
        self.assertEqual(len(out), 286)
        glyphs[0x1B001] = "unrelated"
        with self.assertRaisesRegex(ValueError, "Unexpected archaic"):
            supplements.kana_map(sans, "Sans")
        self.assertEqual(supplements.kana_map(sans, "Serif")[0x1B001], "unrelated")

    def test_admin_identity_is_not_glyph_or_codepoint_order(self):
        cmap = {0x20: "space", 0xA0: "space"}
        cmap.update({0x108000 + i: f"gj{9420 - i:06d}" for i in range(9420)})
        source = SimpleNamespace(getBestCmap=lambda: cmap)
        self.assertEqual(supplements.identities(source)[0x108000], "GJ009420")
        cmap[0x108001] = "gj009420"
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            supplements.identities(source)

    def test_approved_curves_are_simple_and_pinned(self):
        from bunsen_gothic.static_proof import outline

        edits = supplements.approved_cursive()
        self.assertIn("GJ000632", edits)
        self.assertEqual(len(edits), 9)
        for name, rings in edits.items():
            with self.subTest(label=name):
                self.assertEqual(gj_check.sample(name), "visual")
                verify_geometry(outline(SimpleNamespace(numberOfContours=1), rings))
        self.assertEqual(gj_check.sample("GJ000541"), "recorded")
        self.assertEqual(gj_check.sample("GJ000548"), "other")

    def test_reject_dead_slots(self):
        font = {
            "glyf": {
                "space": SimpleNamespace(numberOfContours=0),
                "admin": SimpleNamespace(numberOfContours=1),
            }
        }
        keys = {(32,): "space", (160,): "space", (0x100001,): "admin"}
        self.assertEqual(audit.verify_blanks(font, keys, "GJ"), ["U+0020", "U+00A0"])
        keys[0x100002,] = "space"
        with self.assertRaisesRegex(ValueError, "Missing drawing"):
            audit.verify_blanks(font, keys, "GJ")

    def test_marked_hentaigana_stay_in_the_registry(self):
        pairs = repertoire.read_pairs(
            (parts.ROOT / "data/backward-compat-pup.json").read_bytes()
        )
        all_kana = {k: p for k, p in pairs.items() if k[0] in supplements.HENTAIGANA}
        self.assertEqual(len(all_kana), 177)
        self.assertLessEqual(marks.UNGROUPED.items(), all_kana.items())
        self.assertEqual(len({p for p in all_kana.values()}), 177)

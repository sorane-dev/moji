"""End-to-end component checks on synthetic, locally drawn shapes."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from noto_bunsen import geometry, plates
from noto_bunsen.components import (
    assembler,
    audit,
    font,
    library,
    proof,
    recipes,
    recognizer,
    records,
)
from noto_bunsen.components import deconstructor as dc
from noto_bunsen.components.model import Structure
from noto_bunsen.mincho.quickproof.run import impression
from noto_parts import HASHES, sha


# Grid in 160 ppem with pad 4. No installed font or production manifest.
def path(points):
    return [((round((x - 4) * 25.6), round((149 - y) * 25.6)), 1) for x, y in points]


def shape(coat=True, dot=False):
    head = [] if dot else [(32, 48), (32, 16), (42, 16), (42, 48)]
    extra = [(49, 90), (57, 69), (66, 74), (52, 92)] if coat else []
    body = [
        (14, 48),
        *head,
        (64, 48),
        (64, 52),
        (44, 79),
        (44, 87),
        *extra,
        (66, 101),
        (62, 109),
        (44, 92),
        (44, 155),
        (34, 155),
        (34, 89),
        (10, 113),
        (7, 110),
        (33, 78),
        (51, 52),
        (14, 52),
    ]
    side = path([(91, 22), (148, 22), (148, 34), (91, 34)])
    pieces = [path(body), side]
    if dot:
        pieces.insert(0, path([(25, 16), (33, 16), (45, 42), (36, 42)]))
    return dc.glyph(pieces)


TIP = [
    ((0, 0), 1),
    ((0, 560), 1),
    ((340, 530), 1),
    ((337, 465), 0),
    ((274, 440), 0),
    ((260, 432), 1),
    ((260, 0), 1),
]


def altar():
    return dc.glyph(
        [
            path(row)
            for row in [
                [(17, 23), (62, 23), (62, 27), (17, 27)],
                [
                    (10, 53),
                    (69, 53),
                    (69, 57),
                    (44, 57),
                    (44, 155),
                    (34, 155),
                    (34, 57),
                    (10, 57),
                ],
                [(22, 79), (31, 79), (13, 129), (7, 127)],
                [(49, 78), (55, 78), (73, 128), (65, 127)],
                [(96, 28), (140, 28), (140, 40), (96, 40)],
            ]
        ]
    )


COAT = Structure("衤", "vertical")
ALTAR = Structure("示", "bars")
SPIRIT = Structure("礻", "vertical")
DOT = Structure("礻", "dot")
MJ = "MJ000001"


def raster(g):
    return impression(geometry.tiny_face([g]), 1)


def bank(g, form, *, source=False, label=MJ, split=True):
    v = {}
    layout = dc.split(g, form, v, allow_left=split)
    kind = "noto" if source else "bunsen"
    meta = {
        "kind": kind,
        "font": HASHES["Serif"] if source else "sample",
        "upright": {"outline": TIP, "source": ["庭", "JP", "sample"]},
    }
    entry = {
        "sequence": "U+4100 U+E0100",
        "gid": 1,
        "cid": ["衣", "JP", label] if source else None,
        "inputs": [[0x4100, 0xE0100], [0x101111]],
    }
    return library.Bank(meta, {label: entry}, {label: layout}, v)


class Reader(unittest.TestCase):
    def test_five_ink_signatures(self):
        for g, expected in [
            (shape(), COAT),
            (shape(False), SPIRIT),
            (shape(False, True), DOT),
            (shape(True, True), Structure("衤", "dot")),
            (altar(), ALTAR),
        ]:
            with self.subTest(expected=expected):
                image = raster(g)
                obj = recognizer.read(image)
                self.assertEqual(obj.shape, expected)
                image[:, 83:] = 0
                self.assertIsNone(recognizer.read(image))
                self.assertEqual(recognizer.read(image, isolated=True).shape, expected)

    def test_unreliable_masks(self):
        image = raster(shape())
        image[7:44, :47] = 0
        self.assertIsNone(recognizer.read(image))
        a, b = [raster(shape(flag)) for flag in (True, False)]
        uncertain = np.where(b >= 150, 255, np.where(a >= 100, 120, 0)).astype(np.uint8)
        self.assertIsNone(recognizer.read(uncertain))
        self.assertIsNone(recognizer.read(np.zeros_like(a)))
        for bad in (a[4:], a.astype(float)):
            with self.assertRaises(ValueError):
                recognizer.read(bad)

    def test_distant_branch_and_connected_bars(self):
        image = raster(shape(False))
        # A descending stroke meets a stroke of the adjacent part.
        cv2.line(image, (65, 104), (79, 65), 255, 4)
        self.assertEqual(recognizer.read(image).shape, SPIRIT)
        image = raster(altar())
        image[25:56, 36:40] = 255
        self.assertIsNone(recognizer.read(image))

    def test_portable_structure(self):
        self.assertEqual(Structure.parse(ALTAR.tree()), ALTAR)
        for change in (
            {"op": "⿱"},
            {"x": 20},
            {"children": []},
            {"children": [{"part": []}, {}]},
        ):
            with self.assertRaises(ValueError):
                Structure.parse(COAT.tree() | change)
        tree = COAT.tree()
        tree["children"][1]["gid"] = 7
        with self.assertRaises(ValueError):
            Structure.parse(tree)

    def test_compare_states(self):
        self.assertEqual(audit.status(None, None), "unclassified")
        self.assertEqual(audit.status(COAT, None), "unresolved")
        self.assertEqual(audit.status(COAT, DOT), "part")
        self.assertEqual(audit.status(SPIRIT, DOT), "head")
        self.assertEqual(audit.status(DOT, DOT), "match")


class Vectors(unittest.TestCase):
    def test_keep_disconnected_paths_in_order(self):
        g = altar()
        rows = list(dc.contours(g))
        # Interleave left and right and reverse the original left order.
        g = dc.glyph([rows[j] for j in (2, 4, 3, 1, 0)])
        b = bank(g, ALTAR)
        layout = dc.Layout.parse(json.loads(json.dumps(b.layouts[MJ].record())))
        lib = json.loads(json.dumps(b.vectors))
        self.assertEqual(layout.pieces[0].slots, (0, 2, 3, 4))
        self.assertEqual(dc.restore(layout, lib).compile(None), g.compile(None))
        self.assertFalse(library.isolate({MJ: layout}, lib))

    def test_whole_and_head_are_never_donors(self):
        for g, form, role in [
            (shape(), COAT, "whole"),
            (shape(False, True), DOT, "head"),
        ]:
            b = bank(g, form, split=False)
            self.assertEqual(b.layouts[MJ].pieces[0].role, role)
            self.assertEqual(b.glyph(MJ).compile(None), g.compile(None))
            self.assertEqual(library.isolate(b.layouts, b.vectors), {MJ: "shared"})

    def test_invalid_layout_and_index(self):
        b = bank(shape(), COAT)
        layout = b.layouts[MJ]
        left, right = layout.pieces
        for slots in ((0,), (4,)):
            with self.assertRaises(ValueError):
                dc.restore(
                    replace(layout, pieces=(left, replace(right, slots=slots))),
                    b.vectors,
                )
        with self.assertRaises(ValueError):
            dc.restore(layout, {})

    def test_translation_reuses_one_part(self):
        db = {}
        rows = list(dc.contours(shape()))
        a = dc.Piece.store("left", rows, [0], db)
        b = dc.Piece.store("left", dc.subtract(rows, 34, -98), [0], db)
        self.assertEqual(a.key, b.key)
        self.assertFalse(recipes.equivalent(a, b))
        self.assertEqual(a.placed(db), b.placed(db, (34, -98)))


class Assembly(unittest.TestCase):
    def setUp(self):
        self.before = bank(shape(False), SPIRIT)
        self.donor = bank(shape(), COAT, source=True, label="cid11001")

    def test_exchange(self):
        r = assembler.compose(MJ, self.before, self.donor, COAT)
        self.assertEqual(r.action, "exchange")
        self.assertEqual(r.glyph.compile(None), shape().compile(None))
        self.assertEqual((r.detail["rank"], r.detail["candidates"]), (1, 1))
        self.assertFalse(recipes.exchange_rows(MJ, self.before, self.donor, r.detail))
        self.assertEqual(
            proof.prepare(self.before, self.donor, None)[MJ].action, "restore"
        )
        self.assertEqual(proof.prepare(self.before, self.donor, {})[MJ].action, "hold")

    def test_point_replacement_and_rest(self):
        for split in (False, True):
            g = shape(False, True)
            b = bank(g, DOT, split=split)
            r = assembler.compose(MJ, b, self.donor, SPIRIT)
            self.assertEqual(r.action, "upright")
            self.assertEqual(recognizer.read(raster(r.glyph)).shape, SPIRIT)
            self.assertEqual(list(dc.contours(g))[-1], list(dc.contours(r.glyph))[-1])
            self.assertFalse((raster(r.glyph)[50:, :] != raster(g)[50:, :]).any())

    def test_unknown_or_joined_hold(self):
        for b, target in [
            (self.before, ALTAR),
            (bank(shape(False), SPIRIT, split=False), COAT),
        ]:
            r = assembler.compose(MJ, b, self.donor, target)
            self.assertEqual(r.action, "hold")
            self.assertEqual(r.glyph.compile(None), b.glyph(MJ).compile(None))
        with self.assertRaises(ValueError):
            proof.prepare(self.before, self.before, None)
        with self.assertRaises(ValueError):
            proof.prepare(self.before, self.donor, None, {"MJ000002"})
        self.assertEqual(assembler.gap(*([list(dc.contours(shape()))] * 2)), 0)

    def test_compare_rejects_local_ids_and_unaligned_sets(self):
        values = SimpleNamespace(reference="a", specimen="b")
        samples = [audit.Sample({}, ids, {}) for ids in ({MJ: {}}, {"MJ000002": {}})]
        with (
            patch.object(audit.Sample, "load", side_effect=samples),
            self.assertRaises(ValueError),
        ):
            audit.compare(values)
        with (
            patch.object(records, "report", return_value={"registry": None}),
            self.assertRaises(ValueError),
        ):
            audit.Sample.load("raw")

    def test_reproducible_proof_preserves_ivs_without_new_default(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            (p / "LICENSES").mkdir()
            for name in ("NOTICE.txt", "OFL.txt"):
                (p / name).write_text("test fixture", encoding="utf8")
            digests = []
            for n, target in enumerate((COAT, COAT, SPIRIT)):
                out = p / str(n)
                out.mkdir()
                results = proof.prepare(self.before, self.donor, {MJ: target})
                self.assertEqual(font.build(out, p, self.before, results), 2)
                with TTFont(out / font.PROOF) as f:
                    self.assertNotIn(0x4100, f.getBestCmap())
                    self.assertIn(0x101111, f.getBestCmap())
                self.assertEqual(
                    font.compare(out / font.PROOF, self.before, results)["different"],
                    [],
                )
                digests.append(sha(out / font.PROOF))
            self.assertEqual(digests[0], digests[1])
            self.assertNotEqual(digests[0], digests[2])


class Boundaries(unittest.TestCase):
    def test_right_to_read_is_not_right_to_extract(self):
        for digest in (plates.IPA, "other"):
            with self.assertRaises(ValueError):
                library.source_kind(Path("reference.otc"), digest)
        self.assertEqual(library.source_kind(Path("noto.ttc"), HASHES["Serif"]), "noto")

    def test_scoped_records(self):
        with tempfile.TemporaryDirectory() as root:
            place = Path(root) / "results"
            row = {"id": MJ, "tree": COAT.tree()}
            with records.destination(place, "recognize") as (out, meta):
                records.lines(out / "items", [row])
                (out / "nested").mkdir()
                (out / "nested" / "file").write_bytes(b"test")
            self.assertEqual(records.trees(place / "items"), {MJ: COAT})
            self.assertEqual(records.report(place, "recognize"), meta)
            (place / "nested" / "file").write_bytes(b"new")
            with self.assertRaises(ValueError):
                records.report(place, "recognize")
            with self.assertRaises(ValueError), records.destination(place, "recognize"):
                self.fail("An existing report was overwritten")
            for invalid in ([row, row], [row | {"cid": "cid00001"}]):
                records.lines(place / "invalid", invalid)
                with self.assertRaises(ValueError):
                    records.trees(place / "invalid")
            new = place / "bad"
            with self.assertRaises(ValueError), records.destination(new, "recognize"):
                raise ValueError("aborted")
            self.assertFalse(new.exists())


if __name__ == "__main__":
    unittest.main()

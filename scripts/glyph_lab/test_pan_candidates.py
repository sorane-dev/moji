"""Closed-source-list, IVS and holdout invariants for the KAGE-only workflow."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from pan_direct import KEY
from pan_open import CANDIDATE, KAGE
from pan_package import PLANS, archive, check_axis, check_info, check_policy, source_map
from pan_refine import coordinate_grid, register
from pan_refine_eval import guard, overlaps
from pan_registry import LINK, follow, links, registrations
from pan_warp import labels, raster


class Registry(unittest.TestCase):
    def test_two_codepoints_same_registered_mj(self):
        rows = [
            "535A E010A; Moji_Joho; MJ059399",
            "2B9E4 E0100; Moji_Joho; MJ059399",
            "2B9E4 E0101; Adobe-Japan1; CID+998",
        ]
        obs, mj, ids = registrations(rows, {(0x535A, 0xE010A): 8, (0x2B9E4, 0xE0100): 8})
        self.assertEqual(obs["mj_gids"], 1)
        self.assertEqual(obs["mapped"]["Moji_Joho"], 2)
        self.assertEqual(mj, {8: "MJ059399"})
        self.assertEqual(len(ids), 2)

    def test_different_mj_identifiers_may_not_merge(self):
        text = ["2B9E4 E0102; Moji_Joho; MJ059401", "2B9E4 E0103; Moji_Joho; MJ059402"]
        with self.assertRaisesRegex(ValueError, "share a glyph"):
            registrations(text, {KEY: 8, (0x2B9E4, 0xE0103): 8})
        with self.assertRaisesRegex(ValueError, "several glyph"):
            registrations([v.replace("059402", "059401") for v in text], {KEY: 8, (0x2B9E4, 0xE0103): 9})

    def test_nested_aliases_and_cycles(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "dump"
            body = "1:0:0:12:34:181:100"
            path.write_text(
                f" first | u3013 | {LINK}second\n second | u3013 | {LINK}third\n third | t | {body}\n"
            )
            hits = links(path, {"first"})
            self.assertEqual(follow(hits, "first"), (["first", "second", "third"], body))
            hits["third"] = LINK + "first"
            with self.assertRaisesRegex(ValueError, "cycle"):
                follow(hits, "first")
            self.assertIsNone(follow(hits, "absent")[1])


class Candidates(unittest.TestCase):
    def test_disallow_reference_and_changed_plan(self):
        for edition in (None, "ipamj", KAGE, CANDIDATE):
            with self.assertRaises(ValueError):
                check_policy(dict(edition=edition), "fake")
        self.assertEqual(check_policy(dict(edition=KAGE), PLANS[KAGE]), KAGE)
        with self.assertRaises(ValueError):
            check_policy(dict(edition=CANDIDATE), PLANS[KAGE])

    def test_reject_unlisted_edits_and_glyph_sources(self):
        meta = dict(
            edition=KAGE,
            variable=False,
            sample=False,
            style="Mincho",
            group="MJ",
            count=65471,
            plan=PLANS[KAGE],
            sha="font",
            edits={"direct": "abc"},
            source=dict(kage=65467, space=3, notdef=1),
        )
        check_info(meta, KAGE, "font", False)
        for change in [
            dict(sample=True),
            dict(style="Gothic"),
            dict(sha="other"),
            dict(edits={"direct": "abc", "local": "x"}),
            dict(source=dict(bitmap=65467, space=3, notdef=1)),
        ]:
            with self.assertRaises(ValueError):
                check_info(meta | change, KAGE, "font", False)

    def test_reject_sparse_or_partial_font_scan(self):
        cfg = dict(font="a", source="b", geometry=1, step=1)
        report = dict(config=cfg, count=65471, visible=65467, positions=65467 * 401, errors={})
        check_axis(report, "a", "b")
        for change in [
            dict(positions=65467 * 5),
            dict(errors={"9": {}}),
            dict(config=cfg | {"step": 2}),
            dict(config=cfg | {"geometry": 0}),
            dict(config=cfg | {"source": "d"}),
        ]:
            with self.assertRaises(ValueError):
                check_axis(report | change, "a", "b")

    def test_explicit_master_keys_only(self):
        rows = [
            dict(gid=0, source="release", ref=0, codes=[]),
            dict(gid=1, source="space", ref=1, codes=[[32]]),
            dict(gid=2, source="serif", ref=47, codes=[[0x535A, 0xE010A], [0x2B9E4, 0xE0100]]),
        ]
        raw, stats = source_map(rows, {}, set())
        self.assertIn(b"U+535A U+E010A | U+2B9E4 U+E0100", raw)
        self.assertEqual(stats, {"space": 1, "NotoSerifCJKjp-VF-wght400": 1})
        with self.assertRaises(ValueError):
            source_map(rows, {}, {2})
        rows[2]["source"] = "mj"
        with self.assertRaises(ValueError):
            source_map(rows, {}, set())

    def test_archives_reopen_deterministically(self):
        with TemporaryDirectory() as d:
            a = Path(d) / "a.zip"
            b = Path(d) / "b.zip"
            contents = {"Z/file.txt": b"abc", "A.woff2": b"data"}
            self.assertEqual(archive(a, contents), archive(b, dict(reversed(list(contents.items())))))
            self.assertEqual(a.read_bytes(), b.read_bytes())
            with ZipFile(a) as z:
                self.assertEqual(set(z.namelist()), set(contents) | {"SHA256SUMS.txt"})
            with self.assertRaises(ValueError):
                archive(a, {"../secret": b"a"})


class Motion(unittest.TestCase):
    def test_zero_field_and_identical_registration(self):
        src = np.zeros((128, 128), np.uint8)
        src[12:24, 17:97] = 255
        src[15:97, 49:57] = 255
        field = labels(src, src)
        self.assertEqual(field.shape, (4, 32, 32))
        self.assertTrue(np.isfinite(field).all())
        self.assertTrue(((field[3] >= 0) & (field[3] <= 1)).all())
        self.assertTrue(np.array_equal(src, register(src, src, coordinate_grid())))
        self.assertTrue(np.array_equal(src, raster(src, np.zeros((3, 32, 32), np.float32))))
        with self.assertRaises(ValueError):
            raster(src, field)

    def test_screen_rejects_lost_strokes(self):
        x = np.zeros((2, 128, 128), np.uint8)
        x[:, 12:16, 10:110] = 255
        x[:, 22:26, 10:110] = 255
        y = x.copy()
        y[0, 12:16, 10:110] = 0
        z, stats = guard(x, y)
        self.assertTrue(np.array_equal(x, z))
        self.assertEqual(stats["applied"], 1)
        self.assertTrue(np.allclose(overlaps(x, y), [0.5, 1.0]))


if __name__ == "__main__":
    unittest.main()

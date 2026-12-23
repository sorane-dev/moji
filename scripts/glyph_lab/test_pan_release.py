"""Tests for release isolation, build reproducibility and incomplete evidence."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duo_otc
import numpy as np
from check_duo_model import differences
from check_duo_variants import groups_for
from duo_ivs import EXPECTED, extra
from duo_master import ARCHIVE, LICENSE, TERMS
from pan_archive import LAB, PREFIX, Bundle, filename
from pan_bundle import DUO, axes
from pan_master import dump_records
from pan_notice import specimen
from pan_plan import digest
from pan_publish import identity
from pan_release_manifest import (
    DUO_TERMS,
    catalog,
    check_contents,
    checksums,
    verify_scope,
)
from pan_webfonts import SPAN, blocks, ranges
from rebuild import geometries


def package():
    return Bundle("Test", "test", "Mincho", "both", "fixture")


class ReleaseTests(unittest.TestCase):
    def test_model_differences(self):
        row = np.zeros((2, 3, 2), np.float32)
        expected = {1: row, 2: row}
        result = differences(expected, {1: row, 2: row + 0.5})
        self.assertEqual(result.shape, (4, 3, 2))
        self.assertEqual(result.max(), 0.5)
        self.assertEqual(result.mean(), 0.25)

    def test_reject_mismatched_model_output(self):
        row = np.zeros((2, 3, 2), np.float32)
        for actual in ({2: row, 1: row}, {1: row}, {1: row[:1], 2: row}, {1: row + np.nan, 2: row}):
            with self.assertRaises(ValueError):
                differences({1: row, 2: row}, actual)

    def test_deterministic_zip(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            data = {"one": "壱", "two": "弐"}
            checks = []
            for keys in (list(data), list(reversed(data))):
                bundle = package()
                for key in keys:
                    bundle.add(key, data[key])
                path = bundle.write(output, {"entries": len(data)})
                with ZipFile(path) as z:
                    self.assertEqual(
                        check_contents(z, path.stem + "/"),
                        {k: v for k, v in bundle.sums.items() if k != "SHA256SUMS.txt"},
                    )
                checks.append(digest(path))
            self.assertEqual(checks[0], checks[1])

    def test_zip_guards(self):
        b = package()
        b.add("x", "a")
        for name in ["../file", "/absolute", "./invisible", "wrong//path", "x", "bad\\name", "embedded\n"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                b.add(name, "b")
        with self.assertRaises(ValueError):
            b.add("invalid", b"data", "f" * 64)
        with self.assertRaises(ValueError):
            b.add("config", "input=/home/example/work")
        with self.assertRaises(ValueError):
            checksums(("a" * 64 + "  x\n") * 2)

    def test_binary_scope(self):
        self.assertEqual(DUO, {"MJ": "Duo", "GJ": "Mincho"})
        self.assertEqual(len(set(catalog())), 11)
        self.assertIn(filename("BunsenMincho-Duo"), catalog())
        self.assertNotIn("IPA", identity("Duo", "MJ")["family"])
        for face in ("GJ", "EX"):
            with self.assertRaises(ValueError):
                identity("Duo", face)
        meta = {"package": {"kind": "duo"}, "faces": {"MJ": {}, "GJ": {}}, "font_licenses": DUO_TERMS}
        sums = {
            "MJ/" + TERMS: LICENSE,
            "MJ/REPLACE.txt": "ok",
            "MJ/Original/ipamjm00601.zip": ARCHIVE,
            "GJ/OFL.txt": "ok",
            "GJ/LICENSES/ACGJM-OFL.txt": "ok",
        }
        verify_scope(meta, sums)
        for path in ["MJ/OFL.txt", "GJ/BunsenMincho-EX.otf", "extra.otc", "GJ/BunsenGothic-GJ.otf"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_scope(meta, {**sums, path: "unwanted"})
        with self.assertRaises(ValueError):
            verify_scope({**meta, "font_license": "OFL-1.1"}, sums)
        with self.assertRaises(ValueError):
            verify_scope(meta, {**sums, "MJ/Original/ipamjm00601.zip": "wrong"})

    def test_collection_keeps_two_separate_licenses(self):
        meta = {
            "package": {"kind": "duo-otc"},
            "face_order": list(duo_otc.FACES),
            "font_licenses": DUO_TERMS,
            "collections": {"regular": {}, "variable": {}},
            "shared_tables": 0,
            "source_package": filename(PREFIX),
            "development_package": filename(PREFIX + "-Sources"),
        }
        sums = {
            "MJ/" + TERMS: LICENSE,
            "MJ/REPLACE.txt": "ok",
            "MJ/Original/ipamjm00601.zip": ARCHIVE,
            "GJ/OFL.txt": "ok",
            "GJ/LICENSES/ACGJM-OFL.txt": "ok",
            "duo_otc.py": digest(LAB / "duo_otc.py"),
            "BunsenMincho-Duo.otc": "regular",
            "BunsenMincho-Duo-VF.otc": "variable",
        }
        verify_scope(meta, sums)
        for changed in (
            {"font_license": "IPA-1.0"},
            {"font_licenses": {"MJ": "IPA-1.0", "GJ": "IPA-1.0"}},
            {"face_order": ["GJ", "MJ"]},
            {"face_order": ["MJ", "GJ", "EX"]},
            {"shared_tables": 1},
            {"collections": {"regular": {}}},
        ):
            with self.subTest(changed), self.assertRaises(ValueError):
                verify_scope({**meta, **changed}, sums)
        for path in ("another.otc", "MJ/font.OTF", "GJ/other.woff2", "EX/notice", "MJ/OFL.txt"):
            with self.subTest(path), self.assertRaises(ValueError):
                verify_scope(meta, {**sums, path: "extra"})
        with self.assertRaises(ValueError):
            verify_scope(meta, {k: v for k, v in sums.items() if not k.endswith("-VF.otc")})

    def test_exclude_ipa_from_pan(self):
        meta = {
            "package": {"kind": "otc-static"},
            "font_license": "OFL-1.1",
            "faces": {"MJ": 1, "GJ": 2, "EX": 3},
        }
        verify_scope(meta, {"OFL.txt": "ok"})
        for key in ["Original/ipamjm00601.zip", TERMS, "BunsenMinchoDuo-MJ.otf"]:
            with self.assertRaises(ValueError):
                verify_scope(meta, {key: "wrong"})

    def test_monitored_axis(self):
        recipe = {"compiled": {"regular": "r", "variable": "v"}, "count": 61360}
        cfg = {
            "step": 1,
            "geometry": 1,
            "source": "r",
            "font": "v",
            "style": "Duo",
            "group": "MJ",
            "count": 61360,
        }
        report = {
            "config": cfg,
            "visible": 61349,
            "positions": 24600949,
            "count": 61360,
            "flags": {},
            "errors": {},
        }
        self.assertEqual(axes(report, recipe, "Duo", "MJ")["visible"], 61349)
        for change in [
            {"positions": 24600948},
            {"config": dict(cfg, step=10)},
            {"config": dict(cfg, font="changed")},
            {"errors": {"132": "crossing"}},
        ]:
            with self.assertRaises(ValueError):
                axes({**report, **change}, recipe, "Duo", "MJ")

    def test_round_trip_and_edited_masters(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            recipe = {
                "count": 1,
                "geometry": dump_records(root, [({"gid": 0, "kind": "space", "loops": []}, [])], 1),
            }
            self.assertEqual(list(geometries(root, recipe)), [{"gid": 0, "loops": [], "moves": []}])
            p = root / "00000.json.gz"
            p.write_bytes(p.read_bytes() + bytes(1))
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                list(geometries(root, recipe))
            self.assertEqual(len(list(geometries(root, recipe, edited=True))), 1)
            with self.assertRaisesRegex(ValueError, "glyph out of order"):
                dump_records(root, [({"gid": 1, "kind": "space", "loops": []}, [])], 1)

    def test_web_codepoint_partition(self):
        supplementary = set(range(0x20000, 0x20000 + 2 * SPAN + 1))
        self.assertEqual([len(q) for q in blocks(supplementary, "EX")], [SPAN, SPAN, 1])
        scalars = supplementary | {0x20, 0x7E, 0x3042, 0x4E00, 0x9FFF, 0xFF00}
        split = [cp for group in blocks(scalars, "MJ") for cp in group]
        self.assertEqual(sorted(split), sorted(scalars))
        self.assertEqual(list(blocks(scalars, "GJ")), [sorted(scalars)])
        self.assertEqual(list(ranges([32, 65, 66, 0x100000])), ["U+0020", "U+0041-0042", "U+100000"])
        self.assertIn("bunsen-mincho-pancjk.css", specimen("Mincho"))

    def test_variant_groups_merge_aliases_only_within_each_base(self):
        mapping = {
            (0x805A,): 11,
            (0x805A, 0xE0100): 11,
            (0x805A, 0xE0101): 12,
            (0x535A,): 11,
            (0x535A, 0xE0100): 11,
        }
        self.assertEqual(groups_for(mapping), {0x805A: {11, 12}})

    def test_ivs_restoration_uses_source_names(self):
        class Names:
            def getGlyphID(self, name):
                self.called.append(name)
                return int(name.removeprefix("mj"))

        font = Names()
        font.called = []
        self.assertEqual(len(EXPECTED), 8)
        result = extra(font)
        self.assertEqual(len(set(font.called)), 8)
        self.assertEqual(result[0x805A, 0xE0102], 20851)
        self.assertEqual(result[0x805A, 0xE0104], 58367)
        self.assertTrue(all(s.startswith("mj") for s in font.called))

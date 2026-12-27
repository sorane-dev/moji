"""Reject stale manifests, ambiguous sources and partial verification."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTCollection

if __package__:
    from . import gothic_ledger as ledger
    from . import gothic_package as package
    from .gothic_release import digest, save
else:
    import gothic_ledger as ledger
    import gothic_package as package
    from gothic_release import digest, save


class DistributionTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)

    def test_each_face_keeps_a_valid_checksum_after_extraction(self):
        path = self.root / "both.otc"
        bundle = TTCollection()
        for name in ("MJ", "GJ"):
            fb = FontBuilder(1000)
            fb.setupGlyphOrder([".notdef"])
            fb.setupNameTable({"familyName": name})
            fb.font["maxp"].numGlyphs = 1
            bundle.fonts.append(fb.font)
        checks = [{"tables": 3, "glyphs": 1}] * 2
        package.release.save_collection(bundle, path)
        with TTCollection(path, lazy=True) as fonts:
            faces = package.face_details(path, fonts, checks)
            self.assertEqual(faces[0]["offset"], 20)
            self.assertEqual(faces[1]["offset"], 20 + faces[0]["bytes"])
            self.assertNotEqual(faces[0]["sha256"], faces[1]["sha256"])
            offset = fonts[1].reader.tables["head"].offset + 8
        data = bytearray(path.read_bytes())
        data[offset] ^= 1
        path.write_bytes(data)
        with (
            TTCollection(path, lazy=True) as fonts,
            self.assertRaisesRegex(ValueError, "checksum for face 1"),
        ):
            package.face_details(path, fonts, checks)

    def test_reproducible_archives_with_complete_checksums(self):
        d = self.root / "Bundle"
        (d / "MJ").mkdir(parents=True)
        a = d / "MJ/Original.zip"
        a.write_bytes(b"raw")
        b = d / "README.txt"
        b.write_text("文選ゴシック\n", encoding="utf-8")
        stamp = 1798360000
        one, two = self.root / "one.zip", self.root / "two.zip"
        package.archive(d, one, stamp)
        with ZipFile(one) as z:
            text = z.read("Bundle/SHA256SUMS.txt").decode()
            self.assertEqual(
                text, f"{digest(a)}  MJ/Original.zip\n{digest(b)}  README.txt\n"
            )
            self.assertEqual(z.read("Bundle/MJ/Original.zip"), b"raw")
        with self.assertRaisesRegex(ValueError, "Stale"):
            package.archive(d, two, stamp)
        (d / "SHA256SUMS.txt").unlink()
        package.archive(d, two, stamp)
        self.assertEqual(one.read_bytes(), two.read_bytes())

    def test_comparisons_keep_warnings_but_reject_different_inputs(self):
        start = 1
        for label, size in (("valid", 512), ("test", 512), ("reserve", 1536)):
            meta = {
                "sources": {
                    "base": package.release.BASE_HASH,
                    "candidate": "current",
                    "data": "reserve" if label == "reserve" else "main",
                },
                "split": "noto-valid" if label == "valid" else "noto-test",
                "freetype": [2, 13, 2],
                "review": [],
            }
            style = {
                **meta,
                "size": 256,
                "weight": 400,
                "rows": [{"gid": n} for n in range(start, start + size)],
                "groups": {"all": {"count": size}},
                "noto_sans": "reference",
            }
            profiles = {
                **meta,
                "review": ["join", "400_384_support"],
                "count": size,
                "contacts": {"changed": [{"gid": start}]},
                "samples": {
                    f"{w}_{n}": {} for w in (300, 400, 700) for n in (192, 384)
                },
            }
            save(self.root / f"style-{label}.json", style)
            save(self.root / f"profiles-{label}.json", profiles)
            start += size
        reports = package.diagnostics(self.root, "current")
        self.assertEqual(len(reports), 6)
        self.assertEqual(reports["profiles-reserve.json"], profiles)
        with self.assertRaisesRegex(ValueError, "comparison for valid"):
            package.diagnostics(self.root, "unrelated")
        style["rows"][-1]["gid"] = 1
        save(self.root / "style-reserve.json", style)
        with self.assertRaisesRegex(ValueError, "comparison for reserve"):
            package.diagnostics(self.root, "current")

    def test_only_known_notice_trees_from_previous_version(self):
        src = self.root / "prior.zip"
        with ZipFile(src, "w") as z:
            z.writestr(ledger.GOTHIC + "/MJ/NOTICE.txt", b"retain")
            z.writestr(ledger.GOTHIC + "/CODE/old.py", b"omit")
            z.writestr(ledger.GOTHIC + "/GJ/OFL.txt", b"retain")
        with self.assertRaisesRegex(ValueError, "published"):
            ledger.previous(src, self.root / "prior")
        with patch.object(ledger, "GOTHIC_SHA", digest(src)):
            ledger.previous(src, self.root / "prior")
        self.assertFalse((self.root / "prior/CODE").exists())
        p = self.root / "prior/MJ/NOTICE.txt"
        package.notice(self.root / "prior", "MJ/NOTICE.txt", "current")
        self.assertIn("current", p.read_text())
        self.assertTrue(p.read_text().endswith("retain"))

    def test_mixed_order_repairs_are_valid_but_duplicates_are_not(self):
        edits = self.root / "mjclean"
        edits.mkdir()
        subset = edits / "corrected.ttf"
        subset.write_bytes(b"abc")
        for ids, ok in [
            ([9, 2], True),
            ([3, 3], False),
            ([61360], False),
            ([1, -2, 4], False),
        ]:
            save(
                edits / "edits.json",
                {"gids": ids, "index": 0, "subset": digest(subset)},
            )
            if ok:
                self.assertEqual(ledger.edit_sets([edits]), {"mjclean": {2, 9}})
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    ledger.edit_sets([edits, edits])
            else:
                with self.assertRaisesRegex(ValueError, "Invalid MJ"):
                    ledger.edit_sets([edits])
        subset.write_bytes(b"xyz")
        with self.assertRaisesRegex(ValueError, "Changed"):
            ledger.edit_sets([edits])

    def test_provenance_is_quoted_and_preserves_multi_code_mappings(self):
        p = self.root / "sources.tsv"
        ledger.tsv(p, ["gid", "codes"], [[1, "U+0020 | U+00A0"], [2, "\t"]])
        with p.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual([x["codes"] for x in rows], ["U+0020 | U+00A0", "\t"])

    def test_specimen_must_come_from_the_exact_public_file(self):
        path = self.root / "specimen.png"
        path.write_bytes(b"sample")
        record = {
            "font": "tested",
            "png": digest(path),
            "version": package.release.VERSION,
            "runs": [
                {"face": int(w == 500), "weight": w, "gids": [1]}
                for w in range(300, 701, 100)
            ],
        }
        save(path.with_suffix(".json"), record)
        self.assertEqual(package.sample(path, "tested"), record)
        with self.assertRaisesRegex(ValueError, "Unrelated"):
            package.sample(path, "other")
        record["runs"][-1]["gids"] = [0]
        save(path.with_suffix(".json"), record)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            package.sample(path, "tested")
        path.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "Unrelated"):
            package.sample(path, "tested")

    def test_languages_include_all_localized_sfnt_keys_without_duplicates(self):
        keys = [(3, 1, 1041), (3, 1, 1033), (1, 0, 11), (0, 4, 0), (3, 1, 1041)]
        order = package.names.languages(
            SimpleNamespace(platform_id=a, encoding_id=b, language_id=c)
            for a, b, c in keys
        )
        self.assertEqual(order[:2], ((3, 1, 1033), (3, 1, 1041)))
        self.assertEqual(len(order), len(set(order)))
        self.assertTrue(set(keys).issubset(order))

    def test_topology_checks_are_bound_to_output_and_accepted_ids(self):
        a = self.root / "separate-edits"
        b = self.root / "final-edits"
        a.mkdir()
        b.mkdir()
        output = self.root / "BunsenGothic-QA-VF.otc"
        output.write_bytes(b"font")
        (b / "edits.json").write_bytes(b"selected")
        save(a / "verified.json", {"output": "previous", "checked": 1})
        save(
            self.root / "components.json",
            {
                "output": digest(output),
                "input": "previous",
                "rebuilt": 49574,
                "checked": 1,
                "edits": digest(b / "edits.json"),
                "records": {"81": {}},
            },
        )
        chosen = {a.name: {7}, b.name: {81}}
        self.assertEqual(package.parts(self.root, [a, b], chosen), {"81": {}})
        with self.assertRaisesRegex(ValueError, "Component"):
            package.parts(self.root, [a, b], {**chosen, b.name: {83}})
        save(a / "verified.json", {"output": "wrong", "checked": 1})
        with self.assertRaisesRegex(ValueError, "gap"):
            package.parts(self.root, [a, b], chosen)
        output.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Component"):
            package.parts(self.root, [a, b], chosen)

"""Small offline checks for the fixed/VF preview path."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._f_v_a_r import NamedInstance

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bunsen_preview as bp
from compact_collection import combine, extract
from probe_bunsen_024 import regular, trial
from test_bunsen_enhance import _build_synthetic_vf


class BunsenPreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        parts = []
        for i in range(2):
            part = self.folder / f"original-{i}.ttf"
            _build_synthetic_vf(part)
            with TTFont(part) as font:
                table = font["name"]
                table.setName("元の名前", 1, 3, 1, 0x411)
                for key in (3, 4, 5, 6, 16, 25):
                    table.setName("Original", key, 3, 1, 0x409)
                inst = NamedInstance()
                inst.coordinates = {"wght": 300}
                inst.subfamilyNameID = table.addName("Light")
                inst.postscriptNameID = table.addName("BunsenMincho-Light")
                font["fvar"].instances.append(inst)
                font.save(part)
            parts.append(part)
        self.base = self.folder / "base.otc"
        combine(parts, self.base)

    def test_fixed_regular_and_variable_names_are_independent(self):
        fixed = trial(self.base, self.folder / "fixed.otc", "name", regular)
        identities = {1: set(), 3: set(), 6: set()}
        for kind, original in (("Mincho", self.base), ("Gothic", fixed)):
            path = bp.preview(original, self.folder, kind)
            for i, part in enumerate(extract(path, self.folder / "split")):
                with TTFont(part) as font, TTFont(self.base, fontNumber=i) as before:
                    self.assertEqual(font.reader["glyf"], before.reader["glyf"])
                    self.assertEqual(font.reader["hmtx"], before.reader["hmtx"])
                    self.assertEqual("fvar" in font, kind == "Mincho")
                    for key, values in identities.items():
                        values.add(font["name"].getDebugName(key))
                    if kind == "Mincho":
                        instance = font["fvar"].instances[0]
                        name = font["name"].getDebugName(instance.postscriptNameID)
                        self.assertEqual(name, bp.names(kind, i)[2] + "-Light")
                        self.assertEqual(font.reader["gvar"], before.reader["gvar"])
        for values in identities.values():
            self.assertEqual(len(values), 4)

    def test_reject_vf_as_gothic_and_broken_mincho_axis(self):
        with self.assertRaisesRegex(ValueError, "Gothic must be static"):
            bp.preview(self.base, self.folder, "Gothic")
        with TTFont(self.base, fontNumber=0) as font:
            bp.stamp(font, 0, kind="Mincho")
            font["fvar"].axes[0].defaultValue = 500
            with self.assertRaisesRegex(ValueError, "Mincho axis changed"):
                bp.check_face(font, "Mincho", 0)

    def test_archive_is_repeatable_and_hashed(self):
        first, second = self.folder / "one", self.folder / "two"
        files = {"demo.otc": self.base.read_bytes(), "README.txt": b"proof"}
        for dest in (first, second):
            dest.mkdir()
            bp.pack(dest, "Test", files)
        path = next(first.glob("*.zip"))
        self.assertEqual(bp.digest(path), bp.digest(second / path.name))
        with ZipFile(path) as archive:
            root = path.stem + "/"
            decoded = {
                name.removeprefix(root): archive.read(name)
                for name in archive.namelist()
            }
            sums = decoded.pop("SHA256SUMS.txt")
            self.assertEqual(sums, bp.checksums(decoded))
            self.assertEqual(decoded["demo.otc"], files["demo.otc"])

    def test_reject_unknown_offline_viewer_and_archive(self):
        fake = self.folder / "BunsenGothic-v0.24.0.zip"
        fake.write_bytes(b"wrong input")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            bp.unpack(self.folder, self.folder, "Gothic")
        with self.assertRaisesRegex(ValueError, "offline proof"):
            bp.review_package(self.folder, fake)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from fontTools.ttLib import TTCollection, TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compact_collection import combine, digest
from test_bunsen_enhance import _build_synthetic_vf
import promote_bunsen_version as promote


class PromoteBunsenVersionTests(unittest.TestCase):
    def make_collection(self, root: Path) -> Path:
        parts = []
        for index in range(2):
            path = root / f"face-{index}.ttf"
            _build_synthetic_vf(path)
            with TTFont(path) as font:
                font["name"].setName("Bunsen Gothic" if index == 0 else "Bunsen Gothic GJ Face", 1, 3, 1, 1033)
                font["name"].setName("MOJI:Bunsen Gothic VF:Version 0.23.0", 3, 3, 1, 1033)
                font["name"].setName("Version 0.23.0", 5, 3, 1, 1033)
                font.save(path)
            parts.append(path)
        target = root / "BunsenGothic-VF.otc"
        combine(parts, target)
        return target

    def test_archive_version_promotion_keeps_non_metadata_tables(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            otc = self.make_collection(root)
            pkg = root / "BunsenGothic-v0.23.0.zip"
            base = "BunsenGothic-v0.23.0"
            report = {"version": "0.23.0", "collection": {
                "name": "BunsenGothic-VF.otc", "sha256": digest(otc),
                "bytes": otc.stat().st_size, "faces": [{"face": "MJ"}, {"face": "GJ"}],
            }}
            entries = {
                f"{base}/BunsenGothic-VF.otc": otc.read_bytes(),
                f"{base}/QA/verification.json": (json.dumps(report) + "\n").encode(),
                f"{base}/README.txt": b"Bunsen Gothic v0.23.0\n",
            }
            entries[f"{base}/SHA256SUMS.txt"] = "".join(
                f"{digest_bytes(content)}  {name[len(base) + 1:]}\n"
                for name, content in sorted(entries.items())
            ).encode()
            with ZipFile(pkg, "w") as archive:
                for name, content in entries.items():
                    archive.writestr(name, content)
            out = root / "BunsenGothic-v0.24.0.zip"
            promote.promote_archive(pkg, out, "0.24.0", 1_798_440_000)
            with ZipFile(out) as archive:
                new_path = f"BunsenGothic-v0.24.0/BunsenGothic-VF.otc"
                new_font = root / "promoted.otc"
                new_font.write_bytes(archive.read(new_path))
                self.assertIn("0.24.0", archive.read("BunsenGothic-v0.24.0/README.txt").decode())
                self.assertIn("QA/reversion.json", "\n".join(archive.namelist()))
                report = json.loads(archive.read("BunsenGothic-v0.24.0/QA/verification.json"))
                self.assertEqual(report["collection"]["sha256"], digest(new_font))
            with TTCollection(otc, lazy=True) as before, TTCollection(new_font, lazy=True) as after:
                for old, new in zip(before.fonts, after.fonts, strict=True):
                    for table in old.reader.keys():
                        if table not in {"name", "head"}:
                            self.assertEqual(old.reader[table], new.reader[table])

    def test_source_archive_updates_rebuild_version_and_checksum(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "BunsenGothic-Sources-v0.23.0.zip"
            entries = {
                "BunsenGothic-Sources-v0.23.0/CODE/gothic_release.py":
                    b'VERSION = "0.23.0"\nFONT_REVISION = 0.23\n',
                "BunsenGothic-Sources-v0.23.0/Sources/sources.json":
                    b'{"version":"0.23.0","sha256":"old-font-hash"}\n',
            }
            entries["BunsenGothic-Sources-v0.23.0/SHA256SUMS.txt"] = "".join(
                f"{digest_bytes(content)}  {name.split('/', 1)[1]}\n"
                for name, content in sorted(entries.items())
            ).encode()
            with ZipFile(source, "w") as archive:
                for name, content in entries.items():
                    archive.writestr(name, content)
            target = root / "BunsenGothic-Sources-v0.24.0.zip"
            promote.promote_source_archive(
                source, target, "0.23.0", "0.24.0", {"old-font-hash": "new-font-hash"}, 1_798_440_000
            )
            with ZipFile(target) as archive:
                code = archive.read("BunsenGothic-Sources-v0.24.0/CODE/gothic_release.py").decode()
                manifest = json.loads(archive.read("BunsenGothic-Sources-v0.24.0/Sources/sources.json"))
                self.assertIn('VERSION = "0.24.0"', code)
                self.assertIn("FONT_REVISION = 0.24", code)
                self.assertEqual(manifest, {"version": "0.24.0", "sha256": "new-font-hash"})


def digest_bytes(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    unittest.main()

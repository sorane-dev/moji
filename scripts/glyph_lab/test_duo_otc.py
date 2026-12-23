"""Small synthetic CFF directories exercise the collection writer without downloading fonts."""

import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from struct import pack_into
from tempfile import TemporaryDirectory
from unittest.mock import patch

import duo_otc as otc


def face(marker):
    # Use an identical shared-looking second table in both fonts; it must be stored twice.
    data_at = otc.DIRECTORY.size + 2 * otc.TABLE.size
    return (
        otc.DIRECTORY.pack(b"OTTO", 2, 32, 1, 0)
        + otc.TABLE.pack(b"CFF ", 0, data_at, 4)
        + otc.TABLE.pack(b"name", 0, data_at + 4, 3)
        + marker
        + b"dup\0"
    )


class DuoCollections(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.inputs = {}
        for group in otc.FACES:
            f = self.root / group / otc.name(group, "regular")
            f.parent.mkdir()
            f.write_bytes(face(group.encode() * 2))
            self.inputs[group] = f
        pins = {g: otc.digest(f) for g, f in self.inputs.items()}
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(otc.HASHES, {"regular": pins}, clear=True))
        stack.enter_context(redirect_stdout(StringIO()))
        self.path = otc.pack(self.root, self.root / "otc", "regular")
        self.dest = self.root / "split"

    def test_exact_roundtrip(self):
        info = otc.verify(self.path, "regular")
        self.assertEqual(self.path.read_bytes().count(b"dup\0"), 2)
        self.assertEqual(
            info["bytes"], otc.HEADER.size + sum(p.stat().st_size for p in self.inputs.values())
        )
        self.assertEqual(list(info["faces"]), ["MJ", "GJ"])
        recovered = otc.split(self.path, self.dest)
        self.assertEqual(otc.split(self.path, self.dest), recovered)
        for g in otc.FACES:
            self.assertEqual(recovered[g].read_bytes(), self.inputs[g].read_bytes())
            recovered[g].rename(self.dest / recovered[g].name)
        self.assertEqual(otc.pack(self.dest, self.root / "otc", "regular"), self.path)

    def test_reject_changed_face_or_variant(self):
        with self.assertRaisesRegex(ValueError, "unexpected Duo faces"):
            otc.verify(self.path, "variable")
        self.inputs["MJ"].write_bytes(self.inputs["GJ"].read_bytes())
        with self.assertRaisesRegex(ValueError, "wrong input"):
            otc.pack(self.root, self.root / "otc", "regular")
        otc.verify(self.path)

    def test_reject_bad_directory_and_tampering(self):
        raw = self.path.read_bytes()
        _, _, _, first, second = otc.HEADER.unpack_from(raw)
        offset = otc.DIRECTORY.size + 8
        for label, position, value in (
            ("extra face", 8, 3),
            ("misaligned", 16, second - 1),
            ("cross-face", second + offset, first + 44),
            ("overlap", first + offset, first + 48),
            ("duplicate tag", first + otc.DIRECTORY.size, int.from_bytes(b"name", "big")),
            ("replacement", len(raw) - 4, 0),
        ):
            with self.subTest(label):
                broken = bytearray(raw)
                pack_into(">I", broken, position, value)
                self.path.write_bytes(broken)
                with self.assertRaises(ValueError):
                    otc.split(self.path, self.dest)
                self.assertEqual(list(self.dest.iterdir()), [])
        for other in (b"", raw[:30], raw[:-4], raw + b"junk"):
            self.path.write_bytes(other)
            with self.assertRaises(ValueError):
                otc.verify(self.path)

    def test_refuse_conflicting_file_before_writing_either_face(self):
        old = self.dest / "GJ" / self.inputs["GJ"].name
        old.parent.mkdir(parents=True)
        old.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "conflict"):
            otc.split(self.path, self.dest)
        self.assertFalse((self.dest / "MJ").exists())
        self.assertEqual(old.read_bytes(), b"other")
        self.path.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "refusing"):
            otc.pack(self.root, self.path.parent, "regular")
        self.assertEqual(self.path.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()

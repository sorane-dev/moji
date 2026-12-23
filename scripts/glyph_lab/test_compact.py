"""Fast release invariants on artificial sfnt directories and tiny point streams."""

import struct
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from compact_choose import FRAME, choose
from compact_collection import SIGNATURE, combine, extract, inspect
from compact_finish import POINT, stream
from compact_history import STAGES, restore, save
from compact_layout import widths
from duo_otc import DIRECTORY, TABLE


class Compact(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.faces = []
        stack = redirect_stdout(StringIO())
        stack.__enter__()
        self.addCleanup(stack.__exit__, None, None, None)
        for i in range(3):
            path = self.home / f"font{i}.ttf"
            payload = (
                DIRECTORY.pack(SIGNATURE, 1, 16, 0, 0) + TABLE.pack(b"glyf", 0, 28, 4) + bytes([i]) * 4
            )
            path.write_bytes(payload)
            self.faces.append(path)

    def test_independent(self):
        for n in (2, 3):
            dest = self.home / f"duo{n}.otc"
            combine(self.faces[:n], dest)
            files = extract(dest, self.home / "recovered")
            self.assertEqual([f.read_bytes() for f in files], [p.read_bytes() for p in self.faces[:n]])
            files[0].write_bytes(b"not the same")
            with self.assertRaises(ValueError):
                extract(dest, self.home / "recovered")
            self.assertEqual(files[0].read_bytes(), b"not the same")

    def test_reject_cross_face_reference(self):
        path = self.home / "test.otc"
        first, second = combine(self.faces[:2], path)
        data = bytearray(path.read_bytes())
        struct.pack_into(">I", data, first["offset"] + 20, second["offset"] + 28)
        path.write_bytes(data)
        with self.assertRaises(ValueError):
            inspect(path)

    def test_bounds_and_endianness(self):
        header = struct.pack("<4sII", b"BGV1", 2048, 2)
        p = np.zeros(1, POINT)
        p["mat"][0, 2, 1] = -212
        p["flags"][0] = 129
        src = header + struct.pack("<II", 0, 1) + p.tobytes()
        rows = list(stream(src))
        self.assertEqual(len(rows[0][1]), 0)
        self.assertEqual(rows[1][1]["mat"][0, 2, 1], -212)
        with self.assertRaises(ValueError):
            list(stream(src + b"!"))

    def test_replay_history(self):
        for i, folder in enumerate(["masters", *STAGES]):
            root = self.home / folder
            root.mkdir()
            for g in ("MJ", "GJ"):
                (root / (g + ".bgv")).write_bytes(g.encode() + bytes([i]))
        save(self.home, self.home / "history")
        restore(self.home, self.home / "recovered")
        for folder in STAGES:
            for g in ("MJ", "GJ"):
                name = Path(folder) / (g + ".bgv")
                self.assertEqual(
                    (self.home / name).read_bytes(), (self.home / "recovered" / name).read_bytes()
                )

    def test_keep_medium(self):
        values = np.zeros((6, 4), FRAME)
        values["iou"][:, :, 0] = 60000
        for name in ("full", "linear"):
            (self.home / name / "quality").mkdir(parents=True)
            if name == "linear":
                values[2:5]["iou"][:, :, 0] = [
                    [59934, 59989, 59998, 59935],
                    [60066, 59989, 59998, 60050],
                    [60000, 59989, 59998, 60000],
                ]
            for group in ("MJ", "GJ"):
                values.tofile(self.home / name / "quality" / f"Compact-{group}-128-0.bin")
        choose(self.home / "full", self.home / "linear", self.home / "choice")
        self.assertEqual((self.home / "choice/MJ.keep").read_bytes(), bytes([1, 1, 0, 0]))

    def test_layout_exceptions(self):
        a = [(1, 4588, 0, 0, 0)]
        b = [(1, 4592, 0, 0, 0)]
        self.assertEqual(widths("GJ", (32,), a, b, False), 4)
        with self.assertRaises(ValueError):
            widths("MJ", (32,), a, b, False)
        with self.assertRaises(ValueError):
            widths("GJ", (32,), a, [(3, *b[0][1:])], False)
        with self.assertRaises(ValueError):
            widths("GJ", (32,), a, b, True)

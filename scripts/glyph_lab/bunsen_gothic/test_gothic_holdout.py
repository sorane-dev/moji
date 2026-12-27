"""Reserve fresh glyphs rather than Unicode or raster aliases of earlier examples."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import gothic_holdout as extra
    from .gothic_data import digest, save
else:
    import gothic_holdout as extra
    from gothic_data import digest, save


class HoldoutTests(unittest.TestCase):
    def test_gids_compatibility_ideographs_and_previous_pixels(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            sets = {}
            for j, (name, radical) in enumerate(
                [("train", 3), ("valid", 1), ("test", 10)]
            ):
                for offset, key in enumerate((name, "noto-" + name)):
                    d = path / key
                    d.mkdir()
                    index = j * 2 + offset
                    save(
                        d / "rows.json",
                        [{"id": 100 + index, "cp": 0x8C48 + index, "radical": radical}],
                    )
                    for i, kind in enumerate(("mj", "input", "target")):
                        (d / (kind + ".raw")).write_bytes(
                            bytes([1 + 3 * index + i]) * 65536
                        )
                    sets[key] = {
                        "count": 1,
                        "files": {p.name: digest(p) for p in d.iterdir()},
                    }
            save(path / "manifest.json", {"size": 256, "sets": sets})
            ids, text, seen = extra.exclude(path)
            self.assertEqual(len(ids), 6)
            self.assertEqual(len(seen), 18)
            self.assertIn(hashlib.sha256(bytes([17]) * 65536).digest(), seen)
            rows = [
                {"id": x, "cp": k, "radical": r}
                for x, k, r in [
                    (105, 0x5678, 10),
                    (107, 0xF900, 10),
                    (108, 0x5678, 3),
                    (109, 0x5678, 1),
                    (110, 0x5678, 20),
                ]
            ]
            self.assertEqual(extra.eligible(rows, ids, text), [rows[-1]])
            (path / "noto-valid" / "mj.raw").write_bytes(bytes(65536))
            with self.assertRaisesRegex(ValueError, "Digest mismatch"):
                extra.exclude(path)


if __name__ == "__main__":
    unittest.main()

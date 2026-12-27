"""Round-trip an optical checkpoint with partial, empty and stale batches."""

from __future__ import annotations

import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

if __package__:
    from . import gothic_edit_cache as cache
    from .gothic_repair import Entry
    from .test_gothic_axis import variable
else:
    import gothic_edit_cache as cache
    from gothic_repair import Entry
    from test_gothic_axis import variable


class CacheTests(unittest.TestCase):
    def test_round_trip_and_invalidation(self):
        with TemporaryDirectory() as d, variable() as font:
            table = Path(d) / "batch.npz"
            e = Entry(
                font["glyf"]["g0"], font["gvar"].variations["g0"], font["hmtx"]["g0"]
            )
            masks = np.zeros((2, 256, 256), np.uint8)
            ids = [12, 33]
            key = cache.key_for({"font": "a"}, ids, masks)
            rows = [
                (12, None, Counter(fit=1)),
                (33, (e, {"profile": 1}), Counter(screen=2)),
            ]
            cache.store(table, key, rows, font)
            result = cache.load(table, key, ids)
            self.assertEqual(result[0], rows[0])
            actual, stats = result[1][1]
            self.assertEqual(stats, {"profile": 1})
            self.assertEqual(actual.moves, e.moves)
            self.assertEqual(actual.metrics, e.metrics)
            self.assertEqual(actual.glyph.coordinates, e.glyph.coordinates)
            self.assertEqual(result[1][2], Counter(screen=2))
            self.assertNotEqual(key, cache.key_for({"font": "b"}, ids, masks))
            masks[0, 16, 14] = 1
            with self.assertRaises(ValueError):
                cache.load(table, cache.key_for({"font": "a"}, ids, masks), ids)
            with self.assertRaises(ValueError):
                cache.load(table, key, ids[::-1])
            with np.load(table, allow_pickle=False) as data:
                changed = {s: data[s] for s in data.files}
            changed["font"][3] ^= 10
            np.savez(table, **changed)
            with self.assertRaisesRegex(ValueError, "Corrupt"):
                cache.load(table, key, ids)

    def test_empty_result_is_a_completed_batch(self):
        with TemporaryDirectory() as d:
            table = Path(d) / "batch.npz"
            rows = [(44, None, Counter(shape=1))]
            cache.store(table, "empty", rows, None)
            self.assertEqual(cache.load(table, "empty", [44]), rows)
        with self.assertRaises(ValueError):
            cache.key_for({}, [4], [])
        with self.assertRaises(ValueError):
            cache.key_for({}, [4], [np.zeros((1, 256, 256), np.uint8)])


if __name__ == "__main__":
    unittest.main()

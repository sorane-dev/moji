"""Use a real variable WOFF2 and verify exact proof mappings and review priorities."""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from . import gothic_edges as edges
    from . import gothic_proof as proof
    from . import gothic_stability as stability
    from .gothic_fit import compile_face
    from .gothic_quality import ink, render
    from .gothic_screen import Enclosures, columns
    from .test_gothic_axis import ring, variable
else:
    import gothic_edges as edges
    import gothic_proof as proof
    import gothic_stability as stability
    from gothic_fit import compile_face
    from gothic_quality import ink, render
    from gothic_screen import Enclosures, columns
    from test_gothic_axis import ring, variable


class EdgeTests(unittest.TestCase):
    def test_edge_limit_and_stationary_side(self):
        g = ring(120)
        reg = render(compile_face([g]), 1, pad=64)
        ref = Enclosures(reg, 290)
        shifts = list(edges.side_shifts(g, reg, ref, np.array([True])))
        self.assertTrue(shifts)
        self.assertFalse(list(edges.side_shifts(g, reg, ref, np.array([False]))))
        for (k, axis, side, amount), shift in shifts:
            self.assertEqual(k, 0)
            self.assertFalse(shift[:4].any())
            self.assertFalse(shift[:, 1 - axis].any())
            self.assertEqual(abs(shift).max(), amount)
            d = shift[4:, axis]
            self.assertLessEqual(np.ptp(d), 24)
            if side == 0:
                self.assertEqual(d.min(), 0)
            elif side == 1:
                self.assertEqual(d.max(), 0)
            else:
                self.assertEqual(d.min(), -d.max())

    def test_each_primary_area_survives_at_each_weight(self):
        n = len(stability.PRIMARY) + len(stability.PROBES) + len(stability.ADDITIONAL)
        counts = np.zeros((3, n, 2))
        old = [np.array([1, 0, 2]) for _ in range(3 * n)]
        for j in range(3):
            new = old.copy()
            new[n * j + 1] = np.array([0, 1, 2])
            self.assertFalse(edges.retains((old, counts), (new, counts)))
            new[n * j + 1] = np.array([2, 3, 1])
            self.assertTrue(edges.retains((old, counts), (new, counts)))


class ProofTests(unittest.TestCase):
    def test_sampled_edits_cover_the_list(self):
        ids = [30, 5, 20, 8, 83]
        self.assertEqual(proof.sampled(ids, 3), {30, 20, 83})
        self.assertEqual(proof.sampled(ids, None), set(ids))
        self.assertEqual(proof.sampled(ids, 12), set(ids))
        with self.assertRaises(ValueError):
            proof.sampled(ids, 0)

    def test_switching_baselines_keeps_stats_by_gid_and_face(self):
        now = np.zeros((2, len(columns())), dtype=int)
        now[:, 0] = [101, 103]
        now[:, 1] = [3, 4]
        previous = now.copy()
        previous[1, -1] = 2
        entries = [
            {"gid": 103, "stats": now[1, 1:].tolist()},
            {"gid": 103, "stats": None},
        ]
        proof.earlier(entries, now, previous)
        self.assertEqual(entries[0]["earlier"], [0] * 17 + [2])
        self.assertNotIn("earlier", entries[1])
        previous[0, 2] = 2
        with self.assertRaisesRegex(ValueError, "earlier"):
            proof.earlier(entries, now, previous)

    def test_woff2_round_trip_retains_exact_id_and_variations(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "proof.ttf"
            with variable() as f:
                f.save(path)
            blob = proof.subset(path, 0, [1], "BunsenProofX")
            self.assertEqual(blob[:4], b"wOF2")
            buf = io.BytesIO()
            with TTFont(io.BytesIO(blob)) as f:
                self.assertEqual(list(f.getBestCmap()), [proof.PRIVATE])
                self.assertEqual(f["name"].getDebugName(1), "BunsenProofX")
                f.flavor = None
                f.save(buf)
            original = ft.Face(str(path))
            subset = ft.Face.from_bytes(buf.getvalue())
            gid = subset.get_char_index(proof.PRIVATE)
            self.assertGreater(gid, 0)
            values = []
            for weight in (300, 400, 700):
                for face in (original, subset):
                    face.set_var_design_coords([weight])
                mask = render(subset, gid)
                np.testing.assert_array_equal(mask, render(original, 1))
                values.append(ink(mask))
            self.assertLess(values[0], values[1])
            self.assertLess(values[1], values[2])
            for invalid in ([], [1, 1], [2], [0]):
                with self.assertRaises(ValueError):
                    proof.subset(path, 0, invalid, "BunsenProofX")

    def test_data_cannot_end_script(self):
        text = {"name": "</script><script>BAD</script>"}
        encoded = proof.encoded(text)
        self.assertNotIn("<", encoded)
        self.assertEqual(json.loads(encoded), text)

    def test_priority_includes_worsened_and_preexisting_cases(self):
        keys = columns()
        values = np.zeros((3, len(keys)), dtype=int)
        values[:, 0] = [101, 102, 103]
        values[:, keys.index("base_400_32_lost")] = [5, 0, 2]
        values[:, keys.index("candidate_400_32_lost")] = [4, 1, 0]
        values[:, keys.index("candidate_700_16_merged")] = [2, 0, 0]
        self.assertEqual(
            proof.priority(values, 1),
            {101: ["32px 残存", "16px 増加", "16px 残存"], 102: ["32px 増加"]},
        )


if __name__ == "__main__":
    unittest.main()

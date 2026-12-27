"""Measure corresponding strokes at different sizes independently of the fitter."""

from __future__ import annotations

import unittest

import numpy as np

if __package__:
    from . import gothic_profiles as profiles
else:
    import gothic_profiles as profiles


def stem(size, right):
    x = np.zeros((size, size), np.uint8)
    ratio = size // 192
    for y in range(30 * ratio, 150 * ratio):
        end = (60 + right(y / ratio)) * ratio
        x[y, 48 * ratio : int(end)] = 255
        x[y, int(end)] = round(255 * (end - int(end)))
    return x


class ProfileTests(unittest.TestCase):
    def test_contact_transitions_count_pairs_not_merely_totals(self):
        from itertools import combinations

        rng = np.random.default_rng(453)
        for n in range(11):
            t, a, b = rng.integers(0, 4, size=(3, n))
            v = profiles.transitions(t, a, b)
            expected = dict.fromkeys(
                (
                    "joined_both",
                    "join_fixed",
                    "join_added",
                    "split_both",
                    "split_fixed",
                    "split_added",
                ),
                0,
            )
            common = np.flatnonzero((t > 0) & (a > 0) & (b > 0))
            for i, j in combinations(common, 2):
                want, old, new = (x[i] == x[j] for x in (t, a, b))
                if want == old == new:
                    continue
                if old == new:
                    key = "split_both" if want else "joined_both"
                else:
                    key = ("split" if want else "join") + (
                        "_fixed" if want == new else "_added"
                    )
                expected[key] += 1
            self.assertEqual({key: v[key] for key in expected}, expected)
            self.assertEqual(v["compared_pairs"], len(common) * (len(common) - 1) // 2)
            self.assertEqual(
                v["reference_regions"],
                len(common) + v["newly_missing"] + v["recovered"] + v["missing_both"],
            )

    def test_missing_component_is_not_a_fixed_contact(self):
        t = np.array([1, 2, 3])
        a = np.array([1, 1, 2])
        b = np.array([0, 1, 1])
        v = profiles.transitions(t, a, b)
        self.assertEqual(v["join_fixed"], 0)
        self.assertEqual(v["newly_missing"], 1)
        self.assertEqual(v["join_added"], 1)
        row = dict(**v, base_iou=0.75, candidate_iou=0.76)
        report, review = profiles.contact_report([64], [row])
        self.assertEqual(review, ["join", "contacts_support"])
        self.assertEqual(report["changed"][0]["gid"], 64)

    def test_rectangularity_excludes_the_outside_and_shared_counters(self):
        a = np.zeros((96, 96), np.uint8)
        a[10:86, 10:86] = 255
        a[24:60, 22:43] = 0
        a[24:60, 53:74] = 0
        a[64:70, 22:25] = 0
        refs = profiles.rectangles(a)
        self.assertEqual(len(refs), 2)
        np.testing.assert_array_equal(profiles.fills(refs, a), [1.0, 1.0])
        b = a.copy()
        b[24:31, 22:26] = 255
        np.testing.assert_allclose(profiles.fills(refs, b), [1.0 - 28 / 756, 1.0])
        v = profiles.counters(refs, (a, b))
        self.assertEqual(v[8], 1)
        b = a.copy()
        b[38:42, 40:55] = 0
        np.testing.assert_array_equal(profiles.fills(refs, b), [0.0, 0.0])
        merged = profiles.counters(refs, (a, b))
        self.assertEqual(merged[2], 2)
        v = profiles.counter_report([45], [[merged] * 3])
        self.assertIsNone(v["400"]["base_fill"])
        self.assertEqual(v["700"]["inspect"], [45])
        self.assertEqual(profiles.rectangles(a * 0), [])

    def test_fractional_width_changes_and_scale_agree(self):
        slopes = []
        for n in profiles.SIZES:
            a = stem(n, lambda y: (y - 30) * 0.025)
            b = stem(n, lambda _: 1.5)
            v = profiles.compare(a, b)
            self.assertGreater(v[2], 0)
            self.assertEqual(v[0], v[2])
            self.assertAlmostEqual(v[3] / v[2], 0.025, places=4)
            slopes.append(v[3] / v[2])
            np.testing.assert_array_equal(v[5:], 0)
            np.testing.assert_allclose(profiles.compare(a.T, b.T), v)
            np.testing.assert_allclose(profiles.compare(b, a), v[[1, 0, 2, 5, 6, 3, 4]])
        self.assertAlmostEqual(slopes[0], slopes[1], places=4)

    def test_both_edges_turn_with_constant_width(self):
        a = stem(192, lambda _: 0)
        b = np.stack(
            [np.roll(row, round(1.7 * np.cos(i / 5))) for i, row in enumerate(a)]
        )
        v = profiles.compare(b, a)
        self.assertGreater(v[4], 0)
        np.testing.assert_array_equal(v[[3, 5, 6]], 0)

    def test_excluded_and_absent_runs_reported(self):
        a = stem(192, lambda _: 0)
        self.assertEqual(profiles.compare(a, a * 0)[2], 0)
        values = profiles.compare(a, a)[None, :]
        result = profiles.summarize(values, [1])
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["turn"]["gain95"], [0.0, 0.0])
        with self.assertRaisesRegex(ValueError, "No comparable"):
            profiles.summarize(np.zeros((1, 7)), [1])
        with self.assertRaisesRegex(ValueError, "same-size"):
            profiles.compare(a, stem(384, lambda _: 0))

    def test_intersections_must_match_in_both_directions(self):
        a = stem(192, lambda _: 0)
        b = a.copy()
        b[81:94, 49:160] = 255
        v = profiles.compare(a, b)
        self.assertGreater(v[0], v[2])
        self.assertGreater(v[2], 0)
        np.testing.assert_allclose(profiles.compare(b, a), v[[1, 0, 2, 5, 6, 3, 4]])

import unittest

from gj_contacts import Boundary, reason_to_stop, staged


def graph(n, edges=()):
    return Boundary(
        {
            "strokes": list(range(n)),
            "edges": edges,
            "boxes": [[[i, 0, i, 5]] * 2 for i in range(n)],
        }
    )


def hit(name, *indices, rms=0):
    return {"indices": list(indices), "name": name, "rms": rms}


class ContactTests(unittest.TestCase):
    def test_only_stable_contacts_form_groups(self):
        g = graph(5, [(0, 1, 1, 2), (1, 3, 5, 2), (3, 4, 2, 0)])
        self.assertEqual(g.component[1], {0, 1, 3})
        self.assertTrue(g.closed({0, 1, 2, 3}))
        self.assertFalse(g.closed({0, 1}))
        self.assertTrue(g.split(hit("a", 0, 2, 3)))
        self.assertFalse(g.split(hit("a", 0, 1, 3)))

    def test_reference_cannot_bridge_explicit_components(self):
        g = Boundary(
            {"strokes": [0, 2], "edges": [[0, 1, 5, 5], [1, 2, 5, 5]], "boxes": []}
        )
        self.assertTrue(g.closed({0}))

    def test_stop_if_no_larger_complete_component_can_fit(self):
        h = hit("a", 0, 1, 2)
        self.assertEqual(reason_to_stop(graph(3), [h]), "complete")
        self.assertEqual(
            reason_to_stop(graph(13, [(i, i + 1, 1, 1) for i in range(12)]), [h]),
            "too_large",
        )
        self.assertIsNone(reason_to_stop(graph(4), [h, hit("b", 0, 1, 3)]))

    def test_larger_must_cover_all_competitors_and_be_close(self):
        a = hit("a", 0, 1, 2)
        b = hit("b", 1, 2, 3)
        whole = hit("c", 0, 1, 2, 3)
        self.assertEqual(staged(graph(4), [a, b], [a, b, whole]), (whole, "extended"))
        self.assertEqual(staged(graph(4), [a], [a, {**whole, "rms": 1}]), (a, "weaker"))
        self.assertEqual(staged(graph(4), [], [whole]), (whole, "fallback"))
        self.assertEqual(staged(graph(4), [a], [b]), (a, "existing"))
        self.assertEqual(
            staged(graph(5, [(1, 4, 5, 5)]), [a], [a, whole]), (None, "cut")
        )

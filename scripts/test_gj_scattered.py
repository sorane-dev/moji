import unittest

from gj_scattered import check, gaps, interleave, pick


class RetrievalTests(unittest.TestCase):
    def test_insert_actual_neighbor_and_pin_all_hidden_indices(self):
        self.assertEqual(interleave("a$b$c$x$y", 0, 3), ("a$x$b$c$y", [0, 2, 3]))
        self.assertEqual(interleave("x$y$a$b$c", 2, 3), ("x$a$y$b$c", [1, 3, 4]))
        self.assertIsNone(interleave("0:0:0:0$a$b$c$0:0:0:0", 1, 3))

    def test_wrong_indices_are_not_recovery(self):
        ref = {"expected": "u5c71-03", "indices": [0, 2, 3, 4]}
        wrong = {"name": "u5c71-j", "indices": [1, 2, 3, 4], "rms": 0}
        exact = {**wrong, "indices": ref["indices"]}
        self.assertEqual(gaps(exact), 1)
        result = check(ref, [wrong, exact])
        self.assertFalse(result["run_found"])
        self.assertEqual(result["run"], "wrong")
        self.assertTrue(result["skip_found"])
        self.assertEqual(result["skip"], "held")

    def test_superset_preference_can_extend_too_far(self):
        bowl = {"name": "u51f5-j", "indices": [2, 3, 4], "rms": 0.1}
        mountain = {"name": "u5c71-j", "indices": [0, 2, 3, 4], "rms": 2.5}
        self.assertEqual(pick([bowl, mountain]), mountain)
        result = check(
            {"expected": bowl["name"], "indices": bowl["indices"]}, [bowl, mountain]
        )
        self.assertEqual((result["skip"], result["near"]), ("wrong", "match"))
        other = {**mountain, "indices": [1, 2, 3, 4]}
        self.assertIsNone(pick([mountain, other]))

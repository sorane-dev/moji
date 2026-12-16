import json
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from finish_plan import close_groups, covered, flags, pairs, read, save


def mark(x1, x2, kind="missing_marks"):
    return {"kind": kind, "rect": [x1, 0, x2, 8], "area": (x2 - x1) * 8}


class SelectionTests(unittest.TestCase):
    def test_locations_do_not_cancel(self):
        old = [mark(0, 10), mark(8, 18)]
        self.assertFalse(covered(old, [mark(40, 50)]))
        self.assertFalse(covered(old, [mark(0, 10, "new_counters")]))
        self.assertFalse(covered(old, [mark(1, 11), mark(1, 11)]))
        # The left warning can match either proposal and must be reserved for the second.
        self.assertTrue(covered(old, [mark(4, 14), mark(0, 10)]))
        self.assertTrue(covered(old, []))

    def test_white_holes_and_marks_override_a_good_overlap(self):
        old = {
            "valid": True,
            "ref24": 1,
            "gap_sites": [{"start": [10, 20], "end": [15, 20], "declared": False}],
            "topo": {
                "missing_marks": 0,
                "opened_counters": 0,
                "new_counters": 1,
                "cc_diff": 1,
            },
            "regions": [mark(0, 10, "new_counters")],
            "counters": [2, 1, 1],
            "junctions": [0, 2],
            "iou": [0.5] * 4,
        }
        new = json.loads(json.dumps(old))
        self.assertEqual(flags(old, new, False), set())
        new["gap_sites"][0]["start"][0] = 40
        new["counters"][2] = 2
        self.assertEqual(flags(old, new, False), {"gap_location", "white24"})
        new = json.loads(json.dumps(old))
        new["iou"] = [0.499] * 4
        self.assertEqual(flags(old, new, False), set())
        self.assertEqual(len(flags(old, new, True)), 4)
        new["iou"] = [0.8] * 4
        new["counters"] = [2, 0, 0]
        new["regions"] = [mark(50, 60, "new_counters")]
        new["junctions"] = [1, 0]
        self.assertEqual(
            flags(old, new, False), {"white128", "white24", "location", "declared"}
        )

    def test_repeated_member_transmits_ivs_veto(self):
        groups = {"b": {"both", "far"}, "a": {"source", "both"}, "c": {"ok", "ok2"}}
        declined = defaultdict(set)
        declined["source"].add("test")
        close_groups(declined, groups)
        self.assertEqual(set(declined), {"source", "both", "far"})

    def test_duplicate_ivs_row_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)
            line = "x\ta\t1\tg1\tb\t2\tg2\n"
            (d / "ivs_audit.tsv").write_text(
                "base\tvar_a\tgid_a\tkage_a\tvar_b\tgid_b\tkage_b\n" + line + line
            )
            with self.assertRaisesRegex(ValueError, "duplicate pair"):
                pairs(d)
            p = d / "plan.json"
            save(p, {"b": 1, "a": 2})
            self.assertEqual(list(read(p)), ["a", "b"])


if __name__ == "__main__":
    unittest.main()

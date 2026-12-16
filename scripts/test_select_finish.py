"""An improvement in one cell cannot outvote a held or unprinted variant."""

import unittest

from select_finish import PENS, choose, cohort, compose


def example():
    return {
        pen: {key: [key + pen, True, 0, 0] for key in ("one", "two", "three")}
        for pen in PENS
    }


class Subset(unittest.TestCase):
    def test_all_references_share_the_same_fate(self):
        groups = cohort([("a", "z"), ("b", "z"), ("m", "b")], set("azbmx"))
        self.assertEqual(groups, [["a", "b", "m", "z"], ["x"]])
        with self.assertRaises(ValueError):
            cohort([("a", "unknown")], {"a"})

    def test_never_mix_an_ivs_pair(self):
        data = example()
        del data["BookCombined"]["two"]
        data["BookFrame"]["two"][1] = False
        pair = ["one", "two"]
        whole = compose({"": data}, [pair, ["three"]], set(), False)
        plan, counts = whole[""]
        self.assertEqual(counts, {"BookFrame": 1, "BookCombined": 1})
        self.assertEqual(plan["subset"], {"one": "BookFrame", "two": "BookFrame"})
        self.assertEqual(plan["allow"]["one"], "oneBookFrame")
        self.assertEqual(plan["allow"]["three"], "threeBookCombined")
        self.assertEqual(choose([data], pair, {"two"}), "Original")
        del data["Book"]["one"]
        del data["BookFrame"]["one"]
        self.assertEqual(choose([data], pair, set()), "Original")

    def test_joint_and_independent_choices(self):
        light = example()
        regular = example()
        del light["BookCombined"]["one"]
        del light["BookFrame"]["one"]
        data = {"-light": light, "": regular}
        shared = compose(data, [["one"]], set(), True)
        independent = compose(data, [["one"]], set(), False)
        self.assertEqual(shared[""][0]["subset"], {"one": "Book"})
        self.assertEqual(shared["-light"][0]["subset"], {"one": "Book"})
        self.assertEqual(independent[""][0]["subset"], {})
        self.assertEqual(independent["-light"][0]["subset"], {"one": "Book"})
        self.assertEqual(shared[""][0]["optical"]["weight"], "Regular")

    def test_only_verified_changes_compete(self):
        sample = example()
        group = ["one", "two"]
        self.assertEqual(choose([sample], group, set()), "BookCombined")
        sample["BookFrame"]["one"][3] = 2
        self.assertEqual(choose([sample], group, set()), "BookFrame")
        sample["Book"]["one"][2] = 1
        self.assertEqual(choose([sample], group, set()), "Book")
        del sample["Book"]["two"]
        self.assertEqual(choose([sample], group, set()), "BookFrame")
        for pen in PENS:
            for row in sample[pen].values():
                row[1] = False
        self.assertEqual(choose([sample], group, set()), "Original")


if __name__ == "__main__":
    unittest.main()

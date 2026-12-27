"""The optimizer must never consume either of the held-out partitions."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

if __package__:
    from . import gothic_data as data
    from . import gothic_train as training
    from .gothic_kana import partition
else:
    import gothic_data as data
    import gothic_train as training
    from gothic_kana import partition


class DataTests(unittest.TestCase):
    def test_cross_validation_never_trains_on_the_final_kana_test(self):
        rows = [{"cp": cp} for cp in range(0x3041, 0x3097)]
        base = partition(rows)
        tested = set()
        for i in range(5):
            groups = partition(rows, i)
            self.assertEqual(groups["test"], base["test"])
            self.assertFalse(tested.intersection(groups["valid"]))
            self.assertFalse(
                set(groups["valid"] + groups["test"]).intersection(groups["train"])
            )
            tested.update(groups["valid"])
        self.assertEqual(tested, set(base["train"] + base["valid"]))

    def test_kana_syllable_families(self):
        for family in ("かがカガヵ", "あぁアァ", "はばぱハバパ", "つっづヅッツ"):
            self.assertEqual(len({data.kana_family(ord(k)) for k in family}), 1)
        with self.assertRaises(ValueError):
            data.kana_family(0x4E00)

    def test_split_and_aliases(self):
        self.assertEqual(
            [data.split(i) for i in [20, 31, 145]], ["test", "valid", "train"]
        )
        self.assertEqual(data.normal(0xFA59), data.normal(ord("繁")))
        with self.assertRaises(ValueError):
            data.split(0)

    def test_reject_duplicate_and_empty(self):
        seen = set()
        a = np.zeros((256, 256), np.uint8)
        b = a.copy()
        b[:10] = 255
        self.assertFalse(data.deduplicate(seen, (a, b)))
        self.assertTrue(data.deduplicate(seen, (b, b)))
        self.assertFalse(data.deduplicate(seen, (b, b)))

    def test_only_intact_training_partition(self):
        a = np.ones((256, 256), np.uint8)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            row = {"cp": 65, "radical": 2}
            spec = data.save_pairs(root / "train", [(row, [a, a, a])])
            data.save(root / "manifest.json", {"size": 256, "sets": {"train": spec}})
            self.assertEqual(training.read_split(root, "train"), [row])
            (root / "train" / "input.raw").write_bytes(bytes(65536))
            with self.assertRaisesRegex(ValueError, "Digest mismatch"):
                training.read_split(root, "train")
            spec["files"]["input.raw"] = data.digest(root / "train" / "input.raw")
            rows = root / "train" / "rows.json"
            data.save(rows, [{"cp": 65, "radical": 1}])
            spec["files"]["rows.json"] = data.digest(rows)
            data.save(root / "manifest.json", {"size": 256, "sets": {"train": spec}})
            with self.assertRaisesRegex(ValueError, "partition"):
                training.read_split(root, "train")

    def test_enclosed_weight_is_local_and_requires_boost(self):
        a = np.zeros((256, 256), np.uint8)
        a[10:220, 10:220] = 255
        a[20:30, 60:70] = 0
        a[100:170, 120:190] = 0
        a[60:70, 0:80] = 0
        a[180:182, 40:42] = 0
        field = training.enclosures(a)
        self.assertEqual(field.dtype, np.uint8)
        self.assertGreater(field[25, 65], 230)
        self.assertGreater(field[32, 65], 50)
        self.assertEqual(field[65, 65], 0)
        self.assertEqual(field[125, 150], 0)
        self.assertEqual(field[180, 40], 0)
        with self.assertRaisesRegex(ValueError, "positive boost"):
            training.train(None, None, None, enclosed=True)

    def test_emphasis_keeps_both_colours(self):
        a = np.zeros((256, 256), np.uint8)
        a[50:200, 50:200] = 255
        a[80:120, 110:114] = 0
        a[30:34, 80:160] = 255
        mask = training.gaps(a)
        self.assertGreater(mask[99, 111], 200)
        self.assertGreater(mask[31, 84], 200)
        self.assertEqual(mask[150, 150], 0)


if __name__ == "__main__":
    unittest.main()

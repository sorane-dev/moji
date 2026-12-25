import unittest
from unittest.mock import patch

import numpy as np
from distance import encode
from experiment import shift_average
from metrics import measure
from outline import roundtrip
from prepare import split


class LabTests(unittest.TestCase):
    def setUp(self):
        self.mask = np.zeros((128, 128), np.uint8)
        self.mask[15:106, 15:106] = 255
        self.mask[25:96, 25:96] = 0
        self.mask[50:60, 50:60] = 255

    def test_loss_and_join(self):
        lost = self.mask.copy()
        lost[50:60, 50:60] = 0
        self.assertEqual(measure(self.mask, lost)["lost"], 1)
        joined = self.mask.copy()
        joined[20:52, 53] = 255
        self.assertEqual(measure(self.mask, joined)["components_delta"], -1)
        self.assertEqual(measure(self.mask, joined)["lost"], 0)

    def test_sign(self):
        self.mask[0, 0:4] = [1, 127, 128, 254]
        self.assertTrue(np.array_equal(encode(self.mask) >= 128, self.mask >= 128))

    def test_partition(self):
        self.assertEqual(
            [split(x) for x in [130, 131, 132]], ["test", "validation", "train"]
        )

    def test_alignment(self):
        self.mask[-1, -1] = 255
        batch = self.mask[None]

        def identity(path, *_):
            return np.fromfile(path, np.uint8).reshape(batch.shape)

        with (
            patch("experiment.load", return_value=batch),
            patch("experiment.predict", identity),
        ):
            self.assertTrue(
                np.array_equal(shift_average(None, None, 0, batch, "src"), batch)
            )

    def test_real_font(self):
        tiles, _, overflow = roundtrip(self.mask[None], workers=1)
        result = measure(self.mask, tiles[128][0])
        self.assertEqual(result["topology"], 0)
        self.assertGreater(result["iou"], 0.95)
        self.assertEqual(overflow[128], [])


if __name__ == "__main__":
    unittest.main()

"""Offline tests, no actual fonts or private input data required."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from score_hentaigana import (
    CODES,
    METRICS,
    Shape,
    alpha,
    compare,
    data_url,
    load_rows,
    rank,
)


class Scores(unittest.TestCase):
    def test_position_and_shape_are_separate(self):
        pixels = np.zeros((256, 256), dtype=np.uint8)
        pixels[80:152, 68:89] = 255
        a = Shape(pixels)
        b = Shape(np.roll(pixels, 40, axis=1))
        self.assertEqual(compare(a, a)["score"], 1)
        self.assertEqual(compare(a, b), compare(b, a))
        self.assertEqual(compare(a, b), {"raw": 0, "aligned": 1, "boundary": 1, "score": 0.8})
        self.assertLess(compare(a, Shape(pixels.T))["aligned"], 0.5)
        np.testing.assert_array_equal(alpha(data_url(pixels)), pixels)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            Shape(np.zeros((256, 256), dtype=np.uint8))
        with self.assertRaises(ValueError):
            alpha("https://example.com")
        rows = [{"id": str(cp), "cp": f"U+{cp:X}", "score": 0} for cp in CODES]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(rows))
            self.assertEqual(len(load_rows(path)), 286)
            rows[0]["cp"] = rows[1]["cp"]
            path.write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                load_rows(path)

    def test_disagreement_and_impact_block_shortlist(self):
        def row(i, **changes):
            record = {
                "cp": str(i),
                "proposal": i / 10,
                "delta_ipa": 0.5,
                "delta_noto": 0.1,
                "delta_w300": 0.1,
                "delta_w500": 0.1,
                "flags": [],
                "dependent": 0,
                "pinned": 0,
                "downstream": 3,
            }
            for ref in ("noto", "ipa"):
                for key in METRICS[:3]:
                    record["current_" + ref + "_" + key] = 0.3
                    record["proposal_" + ref + "_" + key] = 0.4
            return dict(record, **changes)

        rows = [
            row(1),
            row(2, flags=["描画枠に接触"]),
            row(3, dependent=1),
            row(4, pinned=1),
            row(5, downstream=4),
            row(6, proposal_noto_aligned=0.2),
            row(7, delta_w300=-0.1),
            row(8, delta_noto=-0.01),
        ]
        rank(rows)
        self.assertEqual(rows[0]["old_rank"], 8)
        self.assertFalse(rows[0]["both"])
        self.assertEqual([r["cp"] for r in rows if r["shortlist"]], ["1"])


if __name__ == "__main__":
    unittest.main()

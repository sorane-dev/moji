"""Small synthetic checks, independent of the GlyphWiki archive and Fit-Gap."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from build_part_usage import browse, family, index
from crown_usage import Dictionary, screen, tasks


def ref(name):
    return "99:0:0:0:0:200:200:" + name


class UsageTest(unittest.TestCase):
    def test_family(self):
        self.assertEqual(family("u2f828-02@1", "u52fa"), "u2f828")
        self.assertEqual(family("local", "u97f3"), "u97f3")
        self.assertIsNone(family("u2ff1-u8279-u97f3"))
        self.assertIsNone(family("unrelated"))

    def test_index_and_donors(self):
        stroke = "1:0:0:10:10:180:190"
        placed = "u97f3-04@3"
        raw = ref(placed) + "$" + stroke
        defs = {
            "u97f3-04": "1:0:0:30:30:70:90",
            placed: stroke,
            "u4e01": raw,
            "u4e01-var": raw,
            "u4e02": raw,
            "u4e03-g": raw,  # held out
            "u82cf-var-002": raw,  # known grass range
            "u5000": raw + "$" + ref("alias"),
            "alias": ref("u4491-03"),
            "u4491-03": stroke,
            "u5001": raw + "$" + ref("u97f3-04@9"),
            "u5002": raw + "$" + ref("u5002"),
        }
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "definitions.tsv").write_text(
                "".join(f"{n}\tu3013\t{d}\n" for n, d in defs.items())
            )
            (folder / "placements.tsv").write_text(
                "".join(
                    f"{n}\t0\t{placed}\tbottom\t{ref(placed)}\t20\t60\t180\t180\n"
                    for n, d in defs.items()
                    if d.startswith(raw)
                )
            )
            self.assertEqual(index(folder, db, "abc"), {"bottom": 8})
            page = folder / "view.html"
            browse(db, page)
            self.assertIn('"u97f3":{"bottom":[["u97f3-04@3",8,', page.read_text())
        self.assertEqual(
            db.execute(
                "SELECT COUNT(*) FROM usage WHERE parent_family='u4e01'"
            ).fetchone()[0],
            2,
        )
        dictionary = Dictionary(db, {"u4e03"})
        self.assertIsNone(dictionary.tree("u5000"))
        self.assertIsNone(dictionary.tree("u5001"))
        self.assertIsNone(dictionary.tree("u5002"))
        self.assertEqual(dictionary.tree(placed), {placed: stroke})
        self.assertEqual(
            dictionary.donors("u97f3", "bottom"),
            [{"name": placed, "parent": "u4e01", "support": 2, "entry": ref(placed)}],
        )
        self.assertEqual(dictionary.donors("u97f3", "top"), [])
        row = {
            "cp": "U+8377",
            "choices": [{"char": "音", "donor": "old"}],
            "fit": {"kage": ref("crown") + "$" + ref("old")},
            "deps": {"old": stroke},
        }
        self.assertEqual(list(dictionary.offers(row)), [])  # Identical alias.
        row["deps"]["old"] = defs["u97f3-04"]
        self.assertEqual(len(list(dictionary.offers(row))), 1)
        row["deps"][placed] = "conflicting definition"
        self.assertEqual(list(dictionary.offers(row)), [])

    def test_replacement_positions(self):
        row = {
            "choices": [{"char": "的", "donor": "jmj-1"}],
            "fit": {
                "kage": "$".join(map(ref, ["u8279-03", "u767d-g01", "u2f828-02@3"]))
            },
        }
        self.assertEqual(
            list(tasks(row)),
            [
                (None, "u7684", "bottom", "jmj-1"),
                (1, "u767d", "left", "u767d-g01"),
                (2, "u2f828", "right", "u2f828-02@3"),
            ],
        )

    def test_screen(self):
        def quality(joins):
            return {
                "connectivity": {"joins": joins, "breaks": 0},
                "topology": {"missing_marks": 0},
                "iou": 0.75,
            }

        row = {"fit": {"quality": quality(1), "reference": "target", "image": "before"}}
        fit = {
            "quality": quality(0),
            "image": "after",
            "strokes": [3, 3],
            "subset": False,
        }
        trial = {"fit": fit}
        self.assertEqual(screen(row, trial), "links")
        fit["subset"] = True
        fit["quality"]["topology"]["missing_marks"] = 1
        self.assertEqual(screen(row, trial), "structure")
        fit["quality"] = quality(0)
        fit["quality"]["iou"] = 0.70
        self.assertEqual(screen(row, trial), "overlap")
        fit["quality"] = quality(0)
        fit["strokes"] = [3, 2]
        self.assertEqual(screen(row, trial), "stroke_count")
        fit["strokes"] = [3, 3]
        with patch(
            "crown_usage.ink_crossings",
            side_effect=lambda s: np.array([int(s == "after")]),
        ):
            self.assertEqual(screen(row, trial), "crossings")
        with patch("crown_usage.ink_crossings", return_value=np.zeros(2)):
            self.assertEqual(screen(row, trial), "pass")


if __name__ == "__main__":
    unittest.main()

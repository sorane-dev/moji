"""Ensure text-size regressions and requested changes cannot be dismissed silently."""

import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import gothic_screen as screen
    from .gothic_data import digest, save
    from .gothic_feedback import SCHEMA, review_status
    from .gothic_optical import tuning_sizes
else:
    import gothic_screen as screen
    from gothic_data import digest, save
    from gothic_feedback import SCHEMA, review_status
    from gothic_optical import tuning_sizes

BASE = "0" * 64
CANDIDATE = "1" * 64


class FeedbackTests(unittest.TestCase):
    def test_combined_mode_includes_large_separators(self):
        self.assertEqual(tuning_sizes(False, False), (32, 64))
        self.assertEqual(tuning_sizes(False, True), (32, 64))
        self.assertEqual(tuning_sizes(True, False), (16,))
        self.assertEqual(tuning_sizes(True, True), (16, 32, 64))

    def test_no_netting_across_weights_sizes_or_kinds(self):
        with TemporaryDirectory() as td:
            folder = Path(td)
            table = folder / "screen.tsv"
            data = folder / "screen.json"
            hashes = {"source": "2" * 64, "base": BASE, "candidate": CANDIDATE}
            row = dict.fromkeys(screen.columns()[1:], 0)
            row.update(
                reference=3,
                candidate_300_16_merged=1,
                base_300_16_lost=2,
                base_300_32_merged=1,
                base_400_16_merged=1,
            )
            with table.open("w", newline="") as stream:
                writer = csv.writer(stream, delimiter="\t")
                writer.writerow(screen.columns())
                writer.writerow([5, *row.values()])
            record = {
                "sources": hashes,
                "freetype": screen.ft.version(),
                "sample": 1,
                "components": row,
                "glyphs": {k: int(bool(v)) for k, v in row.items()},
                "tsv": digest(table),
            }
            save(data, record)
            summary, values = screen.read_screen(folder, [5], hashes)
            self.assertEqual(values[0, 0], 5)
            self.assertEqual(screen.regressions(summary), ["300_16_merged"])
            for gids in ([5, 6], [6]):
                with self.assertRaises(ValueError):
                    screen.read_screen(folder, gids, hashes)
            with self.assertRaises(ValueError):
                screen.read_screen(folder, [5], dict(hashes, base=CANDIDATE))
            row["candidate_300_16_merged"] = 0
            save(data, record)
            with self.assertRaisesRegex(ValueError, "totals"):
                screen.read_screen(folder, [5], hashes)
            table.write_text("unrelated")
            with self.assertRaisesRegex(ValueError, "digest"):
                screen.read_screen(folder, [5], hashes)

    def test_any_requested_change_blocks_a_reviewed_build(self):
        with TemporaryDirectory() as td:
            paths = [Path(td) / name for name in ("one.json", "two.json")]
            row = {
                "face": 0,
                "gid": 42,
                "weight": 625,
                "size": 46,
                "verdict": "pass",
                "note": "private",
            }

            def write(rows):
                save(
                    paths[1],
                    {
                        "schema": SCHEMA,
                        "base": BASE,
                        "candidate": CANDIDATE,
                        "records": rows,
                    },
                )

            def check():
                return review_status(paths, (100, 48), BASE, CANDIDATE)

            write([row])
            paths[0].write_bytes(paths[1].read_bytes())
            self.assertEqual(check()["fix"], [])
            write([dict(row, verdict="fix"), dict(row, face=1)])
            report = check()
            self.assertEqual(report["reviewed"], 2)
            self.assertEqual(report["fix"], [(0, 42)])
            self.assertNotIn("private", json.dumps(report))
            with self.assertRaisesRegex(ValueError, "different"):
                review_status(paths, (100, 48), BASE, "4" * 64)
            for invalid in (
                [],
                [row, row],
                [dict(row, gid=True)],
                [dict(row, weight=800)],
                [dict(row, face=-1)],
                [dict(row, gid=48, face=1)],
                [dict(row, verdict="unchecked")],
            ):
                write(invalid)
                with self.assertRaises(ValueError):
                    check()


if __name__ == "__main__":
    unittest.main()

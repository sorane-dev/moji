"""Validate the second model's provenance and the per-glyph switching criteria."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

if __package__:
    from . import gothic_challenger as challenger
    from . import gothic_trial_fit as fitting
    from . import gothic_trials as trials
    from .gothic_data import digest, save
    from .gothic_fit import Result
    from .gothic_screen import WEIGHTS
    from .test_gothic_contacts import strokes
    from .test_gothic_strokes import rounded
else:
    import gothic_challenger as challenger
    import gothic_trial_fit as fitting
    import gothic_trials as trials
    from gothic_data import digest, save
    from gothic_fit import Result
    from gothic_screen import WEIGHTS
    from test_gothic_contacts import strokes
    from test_gothic_strokes import rounded


class TrialTests(unittest.TestCase):
    def test_only_generated_and_unaccented(self):
        plan = {
            2: ("ipa", "aj2"),
            3: ("general", "mj3"),
            4: ("general", "mj4_309a"),
            5: ("kana", "mj5"),
            6: ("general", "mj6"),
        }
        self.assertEqual(trials.selected(plan, None), [3, 6])
        self.assertEqual(trials.selected(plan, [6, 3]), [3, 6])
        for bad in ([2], [4], [5], [3, 3]):
            with self.assertRaises(ValueError):
                trials.selected(plan, bad)

    def test_digest_and_origin_guard_prediction_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mj = root / "source"
            mj.write_bytes(b"font")
            spec = SimpleNamespace(mj=mj, plan=lambda: {3: ("general", "mj3")})
            key = json.dumps({"kind": "gothic-alternative-v1", "font": digest(mj)})
            (block,) = trials.batches(root, key, [3])
            x = strokes()[None, :, :]
            block.write(src=x, pred=x)
            save(
                root / "predictions.json",
                {
                    "key": key,
                    "gids": [3],
                    "batches": {block.path.name: digest(block.path)},
                },
            )
            ((_, result),) = trials.read(root, spec)
            np.testing.assert_array_equal(result["pred"], x)
            block.write(src=x, pred=x * 0)
            with self.assertRaisesRegex(ValueError, "Corrupt"):
                list(trials.read(root, spec))
            mj.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Different"):
                list(trials.read(root, spec))

    def test_trial_rows_pair_masks_with_only_accepted_motion_ids(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            file = root / "fits" / "masks-000.npz"
            mask = strokes()
            record = Result(rounded(), mask, params={"expect": [1] * 7})
            ids = [31, 33, 37]
            fitting.save_fits(
                file, fitting.key({}, file.name), ids, [record, Result(), record]
            )
            loaded = fitting.load_fits(file, fitting.key({}, file.name), ids)
            self.assertEqual([i for i, g in fitting.unpack(loaded)], [31, 37])
            info = {
                "version": {},
                "gids": [31, 37],
                "batches": [{"file": file.name, "gids": ids, "hash": digest(file)}],
            }
            self.assertEqual([i for i, _, _ in fitting.records(root, info)], [31, 37])
            with self.assertRaisesRegex(ValueError, "order"):
                list(fitting.records(root, {**info, "gids": [31, 33, 37]}))
            file.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "Different"):
                list(fitting.records(root, info))

    def test_keep_border_predictions_with_current_fitter(self):
        x = strokes()
        x[0, :] = 255
        with patch.object(fitting, "candidate") as model:
            r, features = fitting.fit_one((x, x))
            self.assertIsNone(features)
            self.assertEqual(r.params["skip"], "border")
            model.assert_not_called()

    def test_perceptual_gain_cannot_compensate_for_unstable_width(self):
        goal = np.array([0.61, 6.0, 9.0, 0.17, 15.0, 0.018, 0.3])
        start = np.array([0.58, 4.0, 7.0, 0.24, 15.0, 0.018, 0.3])
        self.assertGreater(challenger.improvement(start, goal, goal), 0)
        self.assertEqual(challenger.improvement(start, start, goal), 0)
        bad = goal.copy()
        bad[3] = 0.42
        self.assertIsNone(challenger.improvement(start, bad, goal))
        bad[3] = np.nan
        with self.assertRaisesRegex(ValueError, "finite"):
            challenger.improvement(start, bad, goal)

    def test_new_contact_in_bold_blocks_an_otherwise_good_switch(self):
        x = strokes()
        base = {w: x for w in WEIGHTS}
        self.assertTrue(challenger.contacts_match(x, base, base))
        altered = x.copy()
        altered[95:100, 60:80] = 255
        self.assertFalse(challenger.contacts_match(x, base, {**base, 700: altered}))

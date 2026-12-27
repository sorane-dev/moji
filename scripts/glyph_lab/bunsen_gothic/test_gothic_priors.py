"""Character-specific geometric priors should use only the source at inference."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

if __package__:
    from . import gothic_priors as priors
    from .test_gothic_contacts import strokes
else:
    import gothic_priors as priors
    from test_gothic_contacts import strokes


class PriorTests(unittest.TestCase):
    def test_features_distinguish_stems_and_enclosures(self):
        a = strokes()
        b = a.copy()
        b[30:40, 30:150] = 255
        b[170:180, 30:150] = 255
        x, y = priors.features(a), priors.features(b)
        self.assertEqual(x.shape, y.shape)
        self.assertTrue(np.isfinite(x).all() and np.isfinite(y).all())
        self.assertGreater(y[1], x[1])
        self.assertGreater(y[9], x[9])
        self.assertFalse(np.allclose(x, priors.features(a.T)))
        self.assertEqual(priors.style(a)[-1], (a > 0).mean())
        with self.assertRaises(ValueError):
            priors.features(a * 0)
        with self.assertRaises(ValueError):
            priors.features(a[:120])

    def test_predict_seven_quantities_and_reject_bad_pairs(self):
        a = strokes()
        x, y = priors.pair((a, a))
        samples = (x[None, :], y[None, :])
        model = priors.learn(samples, samples)
        np.testing.assert_allclose(model.predict(x[None, :]), y[None, :], atol=1e-8)
        with self.assertRaisesRegex(ValueError, "style"):
            priors.learn(samples, (samples[0], samples[1][:, :4]))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "manifest.json").write_text("{}")
            with (root / "bad.npz").open("wb") as f:
                np.savez(f, meta="{}")
            with self.assertRaisesRegex(ValueError, "Incompatible"):
                priors.restore(root, root / "bad.npz")

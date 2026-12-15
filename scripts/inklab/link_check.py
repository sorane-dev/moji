"""Small exact checks independent of font sources for the shape model."""

from itertools import product
import unittest
import numpy as np

from kana_links import Tree, train, KANA
from kana_joinery import align, angles


class Compare(unittest.TestCase):
    def test_enumerate(self):
        # Four observed decisions, the other variables constant.
        x = np.ones((15, len(KANA), 2), dtype=int)
        x[:, :, 1] = 0
        for j in range(4):
            x[:, j, 0] += np.arange(15) // (j + 2) % 2
        w = np.arange(1.0, 16.0)
        w /= np.sum(w)
        m = train(x, w, "islands")
        q = Tree(m)
        cells = list(q.nodes)
        self.assertEqual(cells, list(KANA[:4]))
        for obs in [{}, {cells[0]: (2, 0)}, {cells[0]: (1, 0), cells[-1]: (2, 1)}]:
            for noise in (0.0, 0.08, 1.0):
                z = q.predict(obs, noise=noise)
                total = {c: np.zeros(2) for c in cells}
                for values in product(range(2), repeat=len(cells)):
                    states = dict(zip(cells, values))
                    p = 1.0
                    for c, k in states.items():
                        prior = m["nodes"][c]["mass"][k]
                        p *= prior
                        if c in obs:
                            p *= noise + (1 - noise) * (k + 1 == obs[c][0]) / prior
                    for edge in m["edges"]:
                        p *= edge["factor"][states[edge["a"]]][states[edge["b"]]]
                    for c, k in states.items():
                        total[c][k] += p
                for c in cells:
                    np.testing.assert_allclose(
                        total[c] / total[c].sum(), z[c] * m["nodes"][c]["mass"], atol=2e-14
                    )

    def test_rare(self):
        x = np.ones((12, len(KANA), 2), int)
        x[:2, :2, 0] = [[2, 2], [3, 3]]
        q = Tree(train(x, np.ones(12) / 12, "joint"))
        self.assertEqual(q.nodes[KANA[0]]["smaller"], [513, 769])
        a, b = KANA[:2]
        # A letter never seen in the training set exerts no influence.
        np.testing.assert_allclose(q.predict({a: (8, 0)})[b], [1.0, 1.0])
        self.assertGreater(q.predict({a: (2, 1)})[b][1], 1.0)

    def test_knots(self):
        x = np.array(
            [
                [[1.0, 0.0], [1.0, 1.0], [0.3, 1.0]],
                [[0.0, 1.0], [-1.0, 1.0], [-1.0, 0.3]],
                [[-1.0, 0.0], [-1.0, -0.9], [-0.6, -1.0]],
                [[0.0, -1.0], [1.0, -1.0], [0.95, -0.8]],
            ]
        )
        item = {"corners": [2], "lengths": [4]}
        y = align(x, item)
        self.assertGreater(max(angles(x, item)), 1.0)
        self.assertLess(max(angles(y, item)), 1e-10)
        np.testing.assert_array_equal(x[:, 0], y[:, 0])
        np.testing.assert_array_equal(x[2, 1], y[2, 1])
        np.testing.assert_array_equal(x[1, 2], y[1, 2])
        np.testing.assert_allclose(align(y, item), y, atol=1e-14)


if __name__ == "__main__":
    unittest.main()

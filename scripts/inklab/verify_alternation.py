"""Brute-force oracle for the chain solver, including locked choices."""

from itertools import product

import numpy as np
from alternation import normalize, propagate, sampled, viterbi


def run():
    rng = np.random.default_rng(6112398)
    count = 0
    for length, k in product([1, 2, 3, 4, 7], [2, 3, 4]):
        labels = np.asarray(list(product(range(k), repeat=length)))
        m = np.arange(length)
        same = (labels[:, 1:] == labels[:, :-1]).astype(float)
        for trial in range(6):
            p = normalize(rng.random((length, k)) ** 2)
            if trial % 2:
                p[-1] = np.eye(k)[-1]
            if trial % 3 == 0:
                p[0] = np.eye(k)[0]
            w = rng.uniform(-5.0, 1.8, length - 1)
            score = p[m[None], labels].prod(1) * np.exp(same @ w)
            posterior = score / score.sum()
            exact = np.stack([np.bincount(z, weights=posterior, minlength=k) for z in labels.T])
            z, e, q, f, g = propagate(p[None], w[None], True)
            np.testing.assert_allclose(z[0], np.log(score.sum()), atol=1e-9)
            np.testing.assert_allclose(e[0], posterior @ same, atol=1e-9)
            np.testing.assert_allclose(q[0], exact, atol=1e-9)
            assert np.array_equal(viterbi(p[None], w[None])[0], labels[np.argmax(score)])
            for j in range(length - 1):
                pair = f[0, j, :, None] * g[0, j + 1, None, :] * np.exp(np.eye(k) * w[j])
                pair /= pair.sum()
                pair_truth = np.zeros((k, k))
                np.add.at(pair_truth, (labels[:, j], labels[:, j + 1]), posterior)
                np.testing.assert_allclose(pair, pair_truth, atol=1e-9)
            if trial == 1:
                total = 30000
                y = sampled(
                    np.repeat(f, total, 0), np.tile(w, (total, 1)), rng.random((total, length))
                )
                np.testing.assert_allclose(
                    (y[..., None] == np.arange(k)).mean(0), exact, atol=0.017
                )
            count += 1
    print("Exact cases", count, "conditional checks and samples passed")


if __name__ == "__main__":
    run()

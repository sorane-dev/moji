"""Design interventions with concomitant changes in related measurements."""

import numpy as np
from kana_data import index, PANEL


def revise(rules, text, values, weight=0.0, size=0.0, stress=0.0, horizontal=0.0, vertical=0.0):
    # Control log mass independently of enlargement; at uniform enlargement
    # perimeter and spread scale linearly while black area scales quadratically.
    controls = np.array([weight, size, stress, horizontal, vertical])
    if not np.all(np.isfinite(controls)) or np.max(np.abs(controls)) > 1.5:
        raise ValueError("調整値は -1.5 から 1.5 の間で指定してください")
    if not np.any(controls):
        return values.copy()
    ids = index(text)
    raw = rules.basis[ids] * rules.scale[ids, :, None]
    return values + response(raw, controls)


def response(raw, controls):
    """Transfer control changes to all observations of the same glyph."""
    weight, size, stress, horizontal, vertical = controls
    g = len(PANEL["train"])
    # The empirical part excludes the global and script-specific independent
    # offsets. Use it to infer the associated directional autocorrelations.
    x = raw[:, :, :g]
    dims = [0, 1, 2, 3, 4, 7]
    p = x[:, dims]
    delta = np.array(
        [
            0.22 * weight + 0.16 * size,
            0.023 * horizontal,
            0.023 * vertical,
            0.08 * size,
            0.08 * size,
            0.062 * stress,
        ]
    )
    cov = p @ p.transpose(0, 2, 1)
    a = cov + np.diag([0.045, 0.01, 0.01, 0.02, 0.02, 0.019]) ** 2
    j = x @ p.transpose(0, 2, 1)
    other = (j @ np.linalg.solve(a, np.broadcast_to(delta[None, :, None], (*p.shape[:2], 1))))[
        :, :, 0
    ]
    other[:, dims] = delta
    return other

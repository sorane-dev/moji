"""Average aligned predictions at sub-tile offsets without wrapping the em edges."""

from __future__ import annotations

import numpy as np

# The model packs 4x4 input tiles. Change the sampling phase in both directions.
PHASES = ((0, 0), (2, 2), (2, -1), (-1, 2))


def shift(images, dx, dy):
    _, height, width = images.shape
    if abs(dx) >= width or abs(dy) >= height:
        raise ValueError("Translation exceeds the em")
    a = np.zeros_like(images)
    a[:, max(0, dy) : min(height, height + dy), max(0, dx) : min(width, width + dx)] = (
        images[
            :,
            max(0, -dy) : min(height, height - dy),
            max(0, -dx) : min(width, width - dx),
        ]
    )
    return a


def interior(images, pad):
    def clear(region):
        return ~region.any(axis=(1, 2))

    return (
        clear(images[:, :pad])
        & clear(images[:, -pad:])
        & clear(images[:, :, :pad])
        & clear(images[:, :, -pad:])
    )


def average(predict, images):
    """Shift the input and undo the exact translation after inference.

    Do not discard real source ink or hide a failed edge in the first prediction.
    Such glyphs keep their original result for the padded retry path.
    """
    if images.dtype != np.uint8 or images.ndim != 3 or not len(images):
        raise ValueError("Expected nonempty uint8 mask batch")
    first = predict(images)
    pad = max(abs(d) for phase in PHASES for d in phase)
    # Predicted paper is often slightly grey. Use the fitter’s 64/255 edge threshold.
    safe = interior(images, pad) & interior(first > 64, pad)
    if not safe.any():
        return first
    total = first[safe].astype(np.uint16)
    batch = images[safe]
    for dx, dy in PHASES[1:]:
        trial = predict(shift(batch, dx, dy))
        total += shift(trial, -dx, -dy)
    result = first.copy()
    result[safe] = np.rint(total / len(PHASES)).astype(np.uint8)
    return result

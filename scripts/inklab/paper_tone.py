"""Ink/paper diagnostics on the full grayscale region before vectorization."""

import numpy as np
import cv2


def signals(images):
    # All quantities are integrated fractions of the body or ink. White
    # wash more than 2 pixels outside any ink tests paper contamination.
    soft = []
    fog = []
    specks = []
    solid = []
    normal = []
    for raw in images:
        x = raw.astype("float32") / 255.0
        black = (raw >= 128).astype("uint8")
        mask = cv2.dilate(black, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        n, _, stats, _ = cv2.connectedComponentsWithStats(black, 8)
        small = stats[1:, cv2.CC_STAT_AREA]
        specks.append(float(np.sum(small < 5)) * 64 / len(x))
        total = max(0.1, float(x.sum()))
        fog.append((x * (1 - mask)).sum() / total)
        soft.append((x * (1.0 - x)).sum() / total)
        solid.append(float((raw > 235).mean()))
        normal.append(
            2.0 * total / (abs(np.diff(x, axis=0)).sum() + abs(np.diff(x, axis=1)).sum() + 0.01)
        )
    return {
        k: np.asarray(v)
        for k, v in dict(halftone=soft, haze=fog, specks=specks, solid=solid, stroke=normal).items()
    }

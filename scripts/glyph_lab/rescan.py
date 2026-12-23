"""Learn the effect of rasterizing an image-derived trace at small sizes.

The two surrogate rasters come from the same single observation. The second
uses quadratic paths rounded to the 2048 design grid. FreeType sees the same
scale, coordinate system and unhinted load flags for every rendering.
"""

import io
from types import SimpleNamespace

import freetype as ft
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path
from large_input import SIDE
from large_input_fit import ALL
from precision import SIZE
from scale_data import teach
from single_precision import GRIDS, render

EM = 2048
TOLERANCE = 0.55


def surrogate(batch, tolerance=TOLERANCE):
    if batch["side"] != SIZE or not batch["paths"] or not (0 < tolerance <= 4):
        raise ValueError("invalid quadratic proposal")
    grid = GRIDS["mj"]
    scale = EM / (10 * SIZE)
    y = (round(0.88 * grid) - grid) * EM / grid
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    table = {}
    for i, path in enumerate(batch["paths"]):
        pen = TTGlyphPen(None)
        converter = Cu2QuPen(pen, tolerance)
        parse_path(path, TransformPen(converter, (scale, 0.0, 0.0, scale, 0.0, y)))
        name = f"g{i}"
        glyph = pen.glyph()
        if not glyph.numberOfContours:
            raise ValueError("no contours")
        glyphs[name] = glyph
        table[0xF0000 + i] = name
    font = FontBuilder(EM, isTTF=True)
    font.setupGlyphOrder(list(glyphs))
    font.setupCharacterMap(table)
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics({name: (EM, g.xMin) for name, g in glyphs.items()})
    font.setupHorizontalHeader(ascent=round(0.88 * EM), descent=round(0.88 * EM) - EM)
    font.setupNameTable({"familyName": "Local quadratic probe", "styleName": "Regular"})
    font.setupOS2()
    font.setupPost()
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def quadratics(batch, sizes=ALL, tolerance=TOLERANCE):
    face = ft.Face(io.BytesIO(surrogate(batch, tolerance)))
    gids = [face.get_char_index(0xF0000 + i) for i in range(len(batch["paths"]))]
    if not all(gids) or len(set(gids)) != len(gids):
        raise ValueError("bad quadratic mapping")
    ref = SimpleNamespace(face=face, gids=gids)
    return {s: teach(ref, s) for s in sizes}


def probes(batch):
    return render(batch, "mj", ALL)[0], quadratics(batch)


def measurements(net, raw, generated, s):
    import torch
    from cell_net import forecast
    from critical import windows
    from fusion_net import predictions
    from large_input import exact

    monitor = net.monitors[s]
    logits, gray, idx, signals = monitor.features(raw)
    estimates = predictions(net.models[s], torch.from_numpy(signals))
    prior = estimates[net.modes[s]]
    logits[idx] = prior
    area = exact(raw, s)
    base = area[idx] - 127.5
    # The first integral prediction is encoded as asinh(coverage - 127.5).
    high = np.sinh(signals[:, 7])
    features = [
        prior,
        np.arcsinh(np.stack(list(estimates.values()), 1)),
        np.arcsinh(base),
        np.arcsinh(gray[idx].astype(np.float32) - 127.5),
        np.arcsinh(high),
        np.arcsinh(windows(logits, idx)),
    ]
    block = []
    for probe in generated:
        contrast = probe[s].astype(np.float32) - 127.5
        ink = probe[SIDE]
        estimate = exact(ink, s)
        observed = contrast[idx]
        naive = estimate[idx] - 127.5
        fine = forecast([monitor.fine], ink, s)[0][idx]
        predicted = observed - naive + base
        refined = observed - fine + high
        error_map = np.abs(ink.astype(np.int16) - raw).astype(np.uint8)
        error = exact(error_map, s)
        cues = np.column_stack(
            [
                observed,
                naive,
                fine,
                observed - naive,
                observed - fine,
                base - naive,
                predicted,
                refined,
                predicted - high,
                error[idx],
                windows(contrast + 127.5 - estimate, idx),
                windows(area - estimate, idx),
                windows(error, idx),
            ]
        )
        features.extend([np.arcsinh(cues), np.tanh(cues[:, :9])])
        block.append(cues[:, :9])
    features.extend([np.arcsinh(block[0] - block[1]), signals[:, 4:]])
    x = np.column_stack(features).astype(np.float32)
    if not np.isfinite(x).all() or len(block) != 2:
        raise ValueError("non-finite trace residuals")
    return logits, gray, idx, x

"""Predict per-character Gothic stroke statistics using only the corresponding Mincho input."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import sklearn
from sklearn.ensemble import ExtraTreesRegressor

if __package__:
    from .gothic_data import digest
    from .gothic_quality import components, ink
    from .gothic_style import FEATURES, complexity, measure
    from .gothic_train import masks, read_split
else:
    from gothic_data import digest
    from gothic_quality import components, ink
    from gothic_style import FEATURES, complexity, measure
    from gothic_train import masks, read_split

FIELDS = (*FEATURES, "coverage")


def features(m):
    """Count runs, gaps and straight edges separately in both directions."""
    if m.shape != (256, 256) or m.dtype != np.uint8 or not np.any(m >= 128):
        raise ValueError("Expected nonempty Mincho mask")
    xy = m >= 128
    dens = xy.sum()
    ys, xs = np.where(xy)
    blk = components(m, False)[1]
    wht = components(m, True)[1]
    common = [
        complexity(m),
        dens,
        xs.std(),
        ys.std(),
        np.ptp(xs),
        np.ptp(ys),
        len(blk),
        sum(blk >= 20),
        blk.max() / dens,
        len(wht),
        sum(wht >= 25),
        sum(wht),
    ]
    for im in (xy, xy.T):
        a = im.astype(np.uint8)
        transitions = np.diff(np.pad(a, ((0, 0), (1, 1))), axis=1) != 0
        cnt = transitions.sum(1) / 2
        scan, coord = np.nonzero(transitions)
        start, end = coord[::2], coord[1::2]
        x = scan[::2]
        widths = end - start
        gaps = (start[1:] - end[:-1])[x[:-1] == x[1:]]
        common.extend(
            [
                cnt.mean(),
                cnt.std(),
                cnt.max(),
                *np.quantile(widths, [0.1, 0.25, 0.5, 0.75, 0.9]),
                sum(widths >= 48),
                sum(widths >= 96),
                *(
                    np.quantile(gaps, [0.1, 0.25, 0.5, 0.75])
                    if len(gaps)
                    else [128] * 4
                ),
            ]
        )
        seek = np.abs(np.diff(a.astype(np.int16), axis=1)).astype(np.uint8)
        for r in [6, 14, 28, 48]:
            common.append(cv2.erode(seek, np.ones((r, 1), np.uint8)).sum())
    return np.array(common, float)


def style(m):
    return np.r_[measure(m), ink(m) / 255 / 65536]


def pair(p):
    a, b = p
    cv2.setNumThreads(1)
    return features(a), style(b)


def version(data):
    root = Path(__file__).parent
    programs = [root / f"gothic_{part}.py" for part in ("priors", "style", "quality")]
    return {
        "manifest": digest(data / "manifest.json"),
        "programs": {p.name: digest(p) for p in programs},
        "sklearn": sklearn.__version__,
        "cv": cv2.__version__,
        "numpy": np.__version__,
    }


def examples(data, name, executor):
    rows = read_split(data, name)
    a, b = (masks(data / name / part) for part in ("mj.raw", "target.raw"))
    src, tgt = zip(
        *executor.map(pair, zip(a, b, strict=True), chunksize=12), strict=True
    )
    print(name, len(rows), flush=True)
    if len(src) != len(rows):
        raise ValueError("Missing style examples")
    return np.array(src), np.array(tgt)


def learn(ipa, noto):
    for x, y in (ipa, noto):
        if (
            x.ndim != 2
            or not len(x)
            or y.shape != (len(x), len(FIELDS))
            or not np.isfinite(x).all()
            or not np.isfinite(y).all()
        ):
            raise ValueError("Invalid style examples")
    model = ExtraTreesRegressor(
        n_estimators=48,
        max_features=0.76,
        min_samples_leaf=12,
        n_jobs=1,
        random_state=133,
    )
    model.fit(
        np.vstack((ipa[0], noto[0])),
        np.vstack((ipa[1], noto[1])),
        sample_weight=np.r_[np.full(len(ipa[0]), 2.0), np.ones(len(noto[0]))],
    )
    return model


def prepare(data, path, workers):
    meta = version(data)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        ipa = examples(data, "train", ex)
        noto = examples(data, "noto-train", ex)
        model = learn(ipa, noto)
        naive = np.median(np.vstack((ipa[1], noto[1])), axis=0)
        for name in ("valid", "noto-valid"):
            src, tgt = examples(data, name, ex)
            pred = model.predict(src)
            print(
                name,
                "median",
                np.mean(abs(tgt - naive), axis=0).round(5),
                "predicted",
                np.mean(abs(tgt - pred), axis=0).round(5),
                flush=True,
            )
    if meta != version(data):
        raise ValueError("Training inputs changed")
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as f:
        np.savez_compressed(
            f,
            meta=json.dumps(meta, sort_keys=True),
            ipa=ipa[0],
            ipa_styles=ipa[1],
            noto=noto[0],
            noto_styles=noto[1],
        )


def restore(data, path):
    with np.load(path, allow_pickle=False) as ar:
        if json.loads(ar["meta"].item()) != version(data):
            raise ValueError("Incompatible style data")
        return learn((ar["ipa"], ar["ipa_styles"]), (ar["noto"], ar["noto_styles"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.out.exists() or args.out.suffix != ".npz" or args.workers < 1:
        p.error("Use new .npz output and positive workers")
    cv2.setNumThreads(1)
    prepare(args.data, args.out, args.workers)


if __name__ == "__main__":
    main()

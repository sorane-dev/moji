"""Read a directional weight change from a few pairs of reference prints.

Only the input supplies paths. The other side only needs an alpha image on
the same body. All displacement estimates are in 1/128 em.
"""

import cv2
import numpy as np

from cut_design import FOUR, family
from elastic_curves import Form, Contours
from print_data import REF, KREF, matrix, indices, distance
from sources import fonts

REFERENCES = dict(kanji=REF, kana=KREF, four=FOUR, hira=KREF[:8], kata=KREF[8:])
S_DIM = 16


def value(sdf, x):
    r = cv2.remap(
        sdf,
        np.asarray(x[:, None, :] - 0.5, dtype=np.float32),
        None,
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=-6.35,
    )
    return r[:, 0]


def observe(form: Form, origin, target):
    x, _, n, ds = form.geometry(form.x)
    src = distance(origin)
    dst = distance(target)
    # Parts may overlap in the design. Downweight hidden edges.
    contrast = np.clip(value(src, x - 0.65 * n) - value(src, x + 0.65 * n), 0.0, 1.0)
    w = ds * contrast
    v = (value(dst, x) - value(src, x)).clip(-5.0, 5.0)
    u = (x - 64.0) / 64.0
    cov = np.c_[n**2, n, n * u]
    signal = np.c_[
        v,
        w,
        (value(src, x - 4 * n) / 4).clip(-1.0, 1.0),
        (value(src, x + 4 * n) / 4).clip(-1.0, 1.0),
    ]
    mass = np.array([origin.sum() / 255.0, target.sum() / 255.0, w.sum()])
    return cov, signal, mass


def estimate(rows):
    # A normal offset, a translation, and separate horizontal and
    # vertical changes of the body. Huber IRLS discounts locally
    # redesigned parts and isolated topological changes.
    a = np.concatenate([r[0] for r in rows])
    s = np.concatenate([r[1] for r in rows])
    b, w = s[:, :2].T
    weights = w / w.sum()
    area = np.vstack([r[2] for r in rows])
    average = (area[:, 1].sum() - area[:, 0].sum()) / area[:, 2].sum()
    z = np.zeros(6)
    for _ in range(5):
        inv = weights * np.minimum(1.0, 0.88 / np.abs(a @ z - b).clip(1.0e-5))
        ata = (a.T * inv) @ a
        z = np.linalg.solve(
            ata + np.diag([0.001, 0.001, 0.007, 0.007, 0.021, 0.021]), (a.T * inv) @ b
        )
    residual = b - a @ z
    dark = area[:, 0] / area[:, 2].clip(1.0)
    steps = (area[:, 1] - area[:, 0]) / area[:, 2].clip(1.0)
    detail = np.array(
        [
            average,
            weights @ np.abs(residual),
            weights @ np.minimum(b, 0.0),
            weights @ np.maximum(b, 0.0),
            np.std(steps),
            np.mean(dark) * 0.5 - 2.0,
            (area[:, 0].mean() / 16384.0) * 4.0 - 1.0,
            np.std(dark),
            weights @ s[:, 2],
            weights @ s[:, 3],
        ]
    )
    style = np.r_[z, detail]
    assert style.shape == (S_DIM,) and np.isfinite(style).all()
    return style.astype(np.float32)


def examples(root, name):
    src, *others = family(name)
    face = Contours(fonts(root)[src])
    ref = "".join(dict.fromkeys("".join(REFERENCES.values())))
    forms = {c: Form(face.get(c)) for c in ref}
    src_images = matrix(root, src)[indices(ref), :, :, 0]
    ans = {}
    for key in others:
        goal = matrix(root, key)[indices(ref), :, :, 0]
        support = {
            c: observe(forms[c], a, b) for c, a, b in zip(ref, src_images, goal, strict=True)
        }
        ans[key] = {k: estimate([support[c] for c in text]) for k, text in REFERENCES.items()}
    face.close()
    return ans


def miter_motion(base, x, s, method):
    # The baselines use exactly the same reference letters as the network.
    if method == "initial":
        return np.zeros_like(x)
    if method == "uniform":
        return base.sum(-2) * s[6]
    if method == "direction":
        return base[:, 0] * s[0] + base[:, 1] * s[1]
    if method == "body":
        return base[:, 0] * s[0] + base[:, 1] * s[1] + s[2:4] + (x - 64.0) / 64.0 * s[4:6]
    raise ValueError(method)

"""Turn a neural field into correctable CFF drafts.

The field is free to change topology. A second *optional* draft constrains
the solution to start from the contour structure of a known Noto master.
Reference-only calibration also estimates how strongly to trust the field.
"""

from dataclasses import dataclass
import numpy as np
import torch

from cubic import displace
from polish import mapping, refine, winding
from press import generate
from prior import calibrate, apply_profile, surface, similarities
from print_data import REF
from swelling import line_values, project, place


def transform_controls(profile):
    scale, shift, thickness = np.tanh(np.asarray(profile, "float32")).reshape(3, 2)
    return 1 + scale * 0.12, shift * (64 * 0.055), 2.7 * thickness


def native(loops, profile):
    scale, shift, amount = transform_controls(profile)
    sign = winding(loops)
    ready = []
    for ops, p in loops:
        pos = (p - 64 - shift) / scale + 64
        data = line_values(ops, pos, sign)
        if data is not None and np.abs(amount).max() > 0.012:
            offset = data[2] ** 2 @ (amount / scale)
            pos = project(data, pos, offset)
        ready.append((ops, pos))
    return ready


def calibrated(frames, controls):
    groups = []
    for j in range(0, len(frames), 64):
        x = surface(torch.from_numpy(frames[j : j + 64].copy()))
        groups.append(apply_profile(x, torch.as_tensor(controls)).numpy())
    return np.concatenate(groups)


def mix_score(geometry, generated, refs):
    # Select one strength for a script from its support set before any query.
    candidates = np.array([0, 0.2, 0.4, 0.6, 0.8, 1.0], dtype="float32")
    v = refs[..., 0].astype("float32") / 255.0
    scores = []
    for t in candidates:
        field = geometry * (1 - t) + generated * t
        p = (field + 0.5).clip(0, 1)
        union = (p + v - p * v).mean((-2, -1))
        similarity = (p * v).mean((-2, -1)) / np.maximum(1.0e-5, union)
        tone = np.abs(p.mean((-2, -1)) - v.mean((-2, -1)))
        score = similarity - 0.6 * tone + 0.015 * (1.0 - (2 * t - 1) ** 2)
        scores.append(float(np.mean(score)))
    # Smooth the decision, especially for probes with uncovered tails.
    logits = np.array(scores) * 88
    weights = np.exp(logits - logits.max())
    return float(weights @ candidates / weights.sum()), scores


@dataclass
class Profile:
    anchor: int
    controls: np.ndarray
    reliance: float
    scores: list
    nearest: int
    extension: float | None

    def description(self):
        return dict(
            anchor=self.anchor,
            controls=self.controls.tolist(),
            reliance=self.reliance,
            scores=self.scores,
            nearest=self.nearest,
            extension=self.extension,
        )


def detect(support, reference, prediction, selection="auto", kana=False):
    from terminals import choose

    nearest = int(np.argmax(similarities(support.transpose(1, 0, 2, 3, 4), reference)))
    extension = None if kana else choose(support, reference)
    if selection == "auto":
        index = nearest if extension is None else int(extension >= 0.5)
    elif selection == "overlap":
        index = nearest
    else:
        index = ["gothic", "mincho"].index(selection)
    controls = calibrate(support[:, index], reference)
    prior = calibrated(support[:, index], controls)
    blend, scores = mix_score(prior, prediction, reference)
    return Profile(index, controls, blend, scores, nearest, extension)


def profiles(network, bases, refs, style, selection="auto"):
    fitted = generate(network, bases, style)
    main = detect(bases[: len(REF)], refs[: len(REF)], fitted[: len(REF)], selection)
    alt = (
        detect(bases[len(REF) :], refs[len(REF) :], fitted[len(REF) :], selection, True)
        if len(refs) > len(REF)
        else main
    )
    return main, alt


def tune_mass(loops, target, anchor):
    initial = sum(polygon_area(ops, t) for ops, t in loops)
    ratio = target / max(1.0, abs(initial))
    if abs(ratio - 1) < 0.003:
        return loops
    for _ in range(3 if ratio < 0.77 else 2 if abs(ratio - 1) > 0.08 else 1):
        loops = place(loops, float(target), np.ones(2), anchor, 0.94)
    return loops


def polygon_area(ops, p):
    # Control polygon area is used only to decide the starting point and
    # number of iterations. The correction integrates the actual cubic curve.
    q = np.roll(p, -1, axis=0)
    return float(0.5 * np.sum(p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]))


def glyphs(paths, sdf, net, flow, style, names, budget=None):
    result = {}
    prior = native(paths, style.controls)
    if "control" in names:
        result["control"] = prior
    if set(names).intersection(("warp", "mass", "equal", "balance", "budget")):
        warped = displace(paths, flow[..., :2], 1.05, 1.0)
        warped = refine(warped, mapping(net), 0.36)
        result["warp"] = warped
        area = float(np.clip(0.5 + net, 0, 1).sum())
        if "mass" in names:
            result["mass"] = place(warped, area, np.ones(2), style.anchor, 0.93)
        if "equal" in names:
            desired = area * style.reliance + float(np.clip(0.5 + sdf, 0, 1).sum()) * (
                1.0 - style.reliance
            )
            result["equal"] = place(warped, desired, np.ones(2), style.anchor, 0.72)
    if "balance" in names:
        result["balance"] = tune_mass(warped, budget, style.anchor)
    if "budget" in names:
        w = result["warp"]
        ratio = budget / max(1.0, abs(sum(polygon_area(ops, t) for ops, t in w)))
        use_profile = ratio < 0.76 or ratio > 1.23
    if "profile" in names or ("budget" in names and use_profile):
        thickness = style.controls.copy()
        thickness[:4] = 0.0
        warped = displace(native(paths, thickness), flow[..., :2], 1.05, 1.0)
        result["profile"] = refine(warped, mapping(net), 0.34)
    if "budget" in names:
        # A large weight change can hide a boundary on the far side of a
        # stroke. Move by its predicted width before seeking the zero level.
        start = result["profile"] if use_profile else w
        result["budget"] = tune_mass(start, budget, style.anchor)
    if "net" in names:
        result["net"] = refine(prior, mapping(net), 0.38)
    for method, level, rigidity in [
        ("guided", 0.55, 0.48),
        ("adapt", style.reliance, 0.48),
        ("soft", style.reliance, 0.19),
        ("rigid", style.reliance, 1.6),
    ]:
        if method in names:
            surface = mapping(net * level + sdf * (1 - level))
            result[method] = refine(prior, surface, rigidity)
    return result


def project_group(paths, x, styles, script, pred, flow, methods=("budget",), amounts=None):
    # 'paths' is a function that reads only a specified source character.
    geometries = {}
    for i, k in enumerate(styles):
        if i == 1 and k is styles[0]:
            geometries[1] = geometries[0]
        else:
            geometries[i] = calibrated(x[:, k.anchor], k.controls)
    results = []
    blend = []
    for j, group in enumerate(script):
        profile = styles[group]
        sdf = geometries[group][j]
        blend.append(profile.reliance * pred[j] + (1 - profile.reliance) * sdf)
        source = paths(j, profile.anchor)
        results.append(
            glyphs(
                source,
                sdf,
                pred[j],
                flow[j],
                profile,
                methods,
                None if amounts is None else amounts[j],
            )
        )
    return {k: [r[k] for r in results] for k in methods}, np.stack(blend)

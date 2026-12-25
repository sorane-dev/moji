"""Repair disagreements only where an extra source raster was supplied.

A virtual target can disagree with real coverage at another scale. For a
failed solve, constrain the measured pixels first and locally split curves
only if this conservative projection cannot converge.
"""

from joint_fit import edit, subdivide
from large_input import SIDE
from polish import likeness
from precision import SIZE
from quality import metrics
from scale_collect import LIMIT, necessary_pixels
from single_precision import render

RETRIES = ((None, 0.0), (4.0, 0.10), (1.5, 0.05))
STEPS = 12


def diagnose(path, actual):
    batch = {"side": SIZE, "paths": [path]}
    masks, _, over = render(batch, "mj", tuple(sorted(actual)))
    contact = {}
    for s, v in masks.items():
        failure = metrics(actual[s], v[0])["changed"]
        if failure:
            contact[s] = {
                (row, col): 1 if actual[s][row, col] >= 128 else -1
                for row, col in necessary_pixels(actual[s], v[0])
            }
    quality = likeness(actual[SIDE][None], masks[SIDE])[0]
    return batch, masks, contact, quality, any(over.values())


def restore(start, measured, *, verbose=False):
    if SIDE not in measured or len(measured) < 2:
        raise ValueError("missing supplemental image")
    original, initial, first, quality, clipped = diagnose(start, measured)
    if not first and not clipped:
        return start
    threshold = quality - LIMIT
    obs = {SIDE: measured[SIDE][None]}
    for span, pull in RETRIES:
        pins = {s: dict(v) for s, v in first.items()}
        batch = original
        images = initial
        if span is not None:
            batch = subdivide(original, [pins], span)
            images = render(batch, "mj", tuple(sorted(measured)))[0]
        for turn in range(STEPS):
            candidate = edit(batch, images, obs, [pins], turn, pull)
            path = candidate["paths"][0]
            batch, images, contact, score, out = diagnose(path, measured)
            if verbose:
                print(span, turn, score, contact, flush=True)
            if not contact and not out and score >= threshold:
                return path
            if score < threshold or out:
                break
            for s, sites in contact.items():
                pins.setdefault(s, {}).update(sites)
    return start


def correct(batch, measured):
    """Recheck all supplied observations. Never use the outcome report."""
    from rescan_data import WIDTH

    paths = list(batch["paths"])
    if batch["side"] != SIZE or len(measured) != len(paths):
        raise ValueError("misaligned retry")
    active = [i for i, d in enumerate(measured) if len(d) > 1]
    changed = []
    failures = []
    for j in range(0, len(active), WIDTH):
        group = active[j : j + WIDTH]
        data = {"side": SIZE, "paths": [paths[i] for i in group]}
        levels = tuple(sorted(set().union(*(measured[i] for i in group))))
        views, _, outside = render(data, "mj", levels)
        for k, i in enumerate(group):
            failure = any(
                k + 1 in outside[s] or metrics(image, views[s][k])["changed"]
                for s, image in measured[i].items()
            )
            if not failure:
                continue
            candidate = restore(paths[i], measured[i])
            if candidate == paths[i]:
                failures.append(i)
            else:
                paths[i] = candidate
                changed.append(i)
    return {"side": SIZE, "paths": paths}, changed, failures


GROUP = "peer-retry"


def policy(root, *, create=False):
    from comparison import read
    from joint_fit import solver
    from metrics import save_json
    from peer_request import policy as acquisition
    from prepare import digest

    path = root / GROUP / "selection.json"
    data = {
        "base": acquisition(root)[1],
        "solver": digest(solver()),
        "retries": [list(a) for a in RETRIES],
        "steps": STEPS,
        "limit": LIMIT,
        "winner": "ask-peer",
        "version": 1,
    }
    if create:
        path.parent.mkdir(exist_ok=True)
        if path.exists():
            raise FileExistsError(path)
        save_json(path, data)
    if read(path) != data:
        raise ValueError("changed sparse retry model or solver binary")
    return digest(path)

"""Evaluate a fixed practice procedure on old and additional controls.

The source and evaluation contours are selected independently. First
synthesize *all* available stumps, then match to the target. Test
characters and typeface identifiers never enter regression.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np
import torch

from sources import ROOT, fonts, hash_of
from tip_practice_inputs import Pens, base_controls, printed, panel
from tip_practice import guide, adjust, subset
from tip_serif import decode
from tip_serif_path import wing
from tip_serif_test import shoulder, together
from tip_transfer_test import height
from tip_exam import measure
from tip_panel import sans
from tip_parallel import data, reference_shapes
from tip_compare import Cast, match
from tip_exchange import FACES, HOLD
from tip_wide import FONTS


MODELS = ("source", "transfer", "short", "practice")
FIELDS = ("arc", "height", "area", "direction", "shoulder", "ink", "predicted", "expected")
ROLES = ("horizontal", "left", "right", "hook")


def measurements(p, f, goal, g, k):
    e = measure(p, goal)
    y = height(p, f, k)
    h = height(goal, g, k)
    area = abs(wing(p, f[:, 3]) - wing(goal, g[:, 3]))
    area[k != 0] = 0
    return np.column_stack([e[:, 0], abs(y - h), area, e[:, 2], shoulder(p, f), e[:, 3], y, h])


def summary(tags, v):
    q = tags[:, 2].astype(int)
    means = np.stack([v[q == j].mean(0, dtype=np.float64) for j in range(4)])
    d = dict(
        n=len(tags),
        nRoles=np.bincount(q, minlength=4).tolist(),
        characters=int(len(np.unique(tags[:, 0]))),
        mean=float(means[:, 0].mean()),
        roles={
            k: means[:, j].round(6).tolist() if k != "area" else round(float(means[0, j]), 6)
            for j, k in enumerate(FIELDS)
        },
    )
    select = q == 0
    t = tags[select]
    framing = dict(chars=t[:, 0], hand=t[:, 1])
    y = np.zeros((len(t), 10))
    y[:, 7] = v[select, 6]
    y[:, 9] = v[select, 7]
    d["contrast"] = together(framing, y)
    return d


def resample(tags, before, after, repeats=2000):
    """One shared weight per character. Scope is these typefaces only."""
    items, ids = np.unique(tags[:, 0], return_inverse=True)
    ids = ids.reshape(-1)
    q = tags[:, 2].astype(int)
    slot = ids * 4 + q
    n = len(items)
    total = np.bincount(slot, minlength=4 * n).reshape(n, 4)
    a = np.column_stack(
        [np.bincount(slot, weights=delta, minlength=4 * n) for delta in (before - after).T[:3]]
    ).reshape(n, 12)
    out = []
    rng = np.random.default_rng(96715)
    for i in range(0, repeats, 100):
        d = rng.integers(n, size=(min(100, repeats - i), n))
        w = np.stack([np.bincount(v, minlength=n) for v in d]).astype(float)
        result = (w @ a).reshape(len(w), 4, 3) / np.maximum((w @ total)[:, :, None], 1.0)
        out.append(result)
    x = np.vstack(out)

    def ci(arr):
        return np.quantile(arr, [0.025, 0.975], axis=0).round(6).tolist()

    return dict(
        arc=ci(x[:, :, 0]), mean=ci(x[:, :, 0].mean(1)), feature=ci(x[:, :, 1]), mass=ci(x[:, 0, 2])
    )


def compare(tags, values, bootstrap=False):
    r = {k: summary(tags, v) for k, v in values.items()}
    wins = values["transfer"][:, 0] - values["practice"][:, 0]
    r.update(
        closer=int((wins > 0.0001).sum()),
        tied=int((abs(wins) <= 0.0001).sum()),
        farther=int((wins < -0.0001).sum()),
    )
    if bootstrap:
        r["gain95"] = resample(tags, values["transfer"], values["practice"])
    return r


def set_controls(m, packet, limit):
    return [guide(m, packet, j, limit) for j in range(4)]


def observations(net, source, packet):
    z, v = net.draw(source)
    out = dict(transfer=z)
    checks = []
    for method, n in [("short", 16), ("practice", 32)]:
        rules = set_controls(net.m, packet, n)
        out[method] = adjust(source["kind"], z, v, rules)
        if n == 32:
            for r in rules:
                checks.append(
                    None
                    if r is None
                    else dict(
                        n=r["count"],
                        weights=r["mix"].round(6).tolist(),
                        loss=r["cost"].round(6).tolist(),
                    )
                )
    return out, checks


def new_targets(root, name):
    base = root / "nibs" / "wide"
    info = json.loads((base / (name + ".json")).read_text())
    assert hash_of(fonts(root)[name]) == info["sha"]
    data = base / (name + ".f32")
    assert hash_of(data) == info["archive"]
    a = np.fromfile(data, dtype="<f4").reshape(-1, 206)
    return a[:, [0, 2, 1]].astype(np.int32), a[:, 4:12], a[:, 12:].reshape(-1, 97, 2), a[:, 3], info


def case(root, pen, ref, source, name, is_sans, view, scope):
    target = printed(root, pen.m, name)
    control = base_controls(root, ref, is_sans)
    packet = pen.packet(control, target)
    split = 6 if scope == "wide" else 2
    ids = source.select(split, is_sans)
    shape = dict(
        kind=source.kind[ids], f=source.feat[ids], x=np.c_[source.queries[ids], source.photo[ids]]
    )
    codes, checks = observations(pen, shape, packet)
    # None of the following information was used by the pen.
    if scope == "wide":
        label, f, v, conf, info = new_targets(root, name)
    else:
        d, points = view
        t = d["tags"]
        use = (t[:, 3] == 2) & (t[:, 0] == FACES.index(name))
        label = t[use, 2:5]
        f = d["features"][use]
        v = points[use]
        conf = np.ones(len(v))
        info = {}
    i, j, distance = match(source.tags[ids], shape["f"], label, f)
    index = ids[i]
    k = shape["kind"][i]
    target = v[j]
    feat = shape["f"][i]
    tags = np.column_stack(
        [
            label[j, 0],
            np.full(
                len(k), [z[0] for z in FONTS].index(name) if scope == "wide" else FACES.index(name)
            ),
            k,
            index,
            distance,
            conf[j],
        ]
    )
    arc = dict(source=source.original[index])
    for field, z in codes.items():
        arc[field] = decode(pen.m, z[i], feat)
    score = {key: measurements(value, feat, target, f[j], k) for key, value in arc.items()}
    if scope == "held":
        with np.load(root / "nibs" / "transfer-held" / "held-kage.npz") as z:
            row = z["pairs"][:, 1]
            from_font = t[row, 0] == FACES.index(name)
            assert np.array_equal(index, z["pairs"][from_font, 0])
            np.testing.assert_allclose(
                codes["transfer"][i], z["paired@1.5-code"][from_font], atol=0.00008
            )
    log = dict(practice=checks, reader=info, sourceCuts=len(ids), targetCuts=len(label))
    extra = dict(letter=label[j, 0], sourceRow=index, targetRow=j, code=codes["practice"][i])
    return tags, score, log, extra


def gather(root, scope, folder):
    ref = Cast(root)
    source = Cast(root / "nibs" / "wide") if scope == "wide" else ref
    pen = Pens(root)
    entries = FONTS if scope == "wide" else [(name, sans(FACES.index(name))) for name in HOLD]
    view = None
    if scope == "held":
        h = data(root, "held")
        view = h, reference_shapes(root, h)
    results = {}
    t = []
    v = []
    programs = []
    for i, (name, flag) in enumerate(entries):
        tag, score, log, record = case(root, pen, ref, source, name, flag, view, scope)
        results[name] = dict(reader=log, results=compare(tag, score))
        print(
            name,
            len(tag),
            "arc",
            *[round(results[name]["results"][key]["mean"], 3) for key in MODELS],
            flush=True,
        )
        t.append(tag)
        v.append(score)
        programs.append(record["code"])
    tags = np.vstack(t)
    scores = {key: np.vstack([u[key] for u in v]) for key in MODELS}
    evaluated = {}
    for what, test in [
        ("all", lambda x: True),
        ("mincho", lambda x: not x[1]),
        ("gothic", lambda x: x[1]),
        ("biz", lambda x: x[0].startswith("BIZUD")),
        ("ipa", lambda x: x[0].startswith("ipaex")),
        ("training", lambda x: x[0].startswith(("Noto", "Shippori"))),
    ]:
        use = np.concatenate([np.full(len(z), test(e)) for e, z in zip(entries, t)])
        if not use.any():
            continue
        a = compare(tags[use], subset(scores, use), True)
        if scope == "wide":
            strict = use & (tags[:, 4] <= 50.0)
            a["within50"] = compare(tags[strict], subset(scores, strict))
        evaluated[what] = a
        print(
            what,
            a["practice"]["n"],
            " ".join(f"{a[k]['mean']:.4f}" for k in MODELS),
            "detail",
            np.round(a["practice"]["roles"]["height"], 2),
            "CI",
            a["gain95"]["mean"],
            flush=True,
        )
    output = dict(
        scope=scope,
        panel=panel(root),
        pen={
            k: hash_of(root / "nibs" / k / "model.safetensors")
            for k in ["paired", "serif-one", "serif-turn"]
        },
        source=source.info,
        fields=FIELDS,
        roles=ROLES,
        results=evaluated,
        faces=results,
    )
    folder.mkdir(parents=True, exist_ok=True)
    np.savez(folder / (scope + ".npz"), tags=tags, code=np.vstack(programs), **scores)
    (folder / (scope + ".json")).write_text(
        json.dumps(output, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--scope", choices=["held", "wide"], default="held")
    p.add_argument("--threads", type=int, default=4)
    o = p.parse_args()
    torch.set_num_threads(o.threads)
    gather(o.root, o.scope, o.root / "nibs" / "practice")

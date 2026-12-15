"""Replay four drafting policies at pre-matched original stroke ends.

Sampling a local end removes its translation. Also score the opening
in page coordinates and the whole em at 128px. These proxies are not
votes for legibility or beauty.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from sources import ROOT, hash_of
from tip_audit import decode
from tip_compare import Cast, match
from tip_editor_score import samples
from tip_labels import CHARS
from tip_practice_eval import measurements, new_targets, resample, ROLES, FIELDS
from tip_practice_gallery import read
from tip_press_audit import frame_rows, place_arc, rows
from tip_wide import FONTS

METHODS = ("original", "practice", "body", "combined")
EXTRA = ("width", "anchor")
PRINTS = ("ink", "enclosures", "inkError", "overlap", "enclosureError")


def selected():
    pool = sorted(set(CHARS["extra"]) - {"葼"})
    return "".join(np.random.default_rng(1160).choice(pool, 128, replace=False))


def compare(root, folder, source, j, frozen):
    name, sans = FONTS[j]
    label, g, goal, _, _ = new_targets(root, name)
    ids = source.select(6, sans)
    src, ref, _ = match(source.tags[ids], source.feat[ids], label, g)
    ids = ids[src]
    basis = frozen[frozen[:, 1] == j]
    assert np.array_equal(ids, basis[:, 3])
    assert np.array_equal(source.tags[ids, 0], label[ref, 0])
    positions, frame = frame_rows(folder, name)
    bank, facts = read(root / "nibs/practice", name)
    draft = json.loads((folder / (name + ".json")).read_text())
    brush = json.loads((folder / (name + ".ink.json")).read_text())
    assert brush["pen"] == facts["models"][1] and source.info["sha"] == facts["models"][2]
    assert draft["n"] == brush["n"] == 10049 and draft["count"] == brush["total"]
    needed = {(c, s, k) for c, s, k in source.tags[ids][:, [0, 4, 5]]}
    assert len(needed) == len(ids)
    new = {}
    for c, (parts, marks), ends, _ in rows(folder, name):
        for (layer, kind, alt, act), mark in zip(ends, marks, strict=True):
            assert mark[:2] == [layer, kind]
            stroke, _, arc = parts[layer]
            key = (ord(c), stroke, kind)
            if key in needed:
                assert key not in new
                raw = decode(arc)
                new[key] = mark[2], raw, alt or raw
    assert needed == set(new)
    curves, body, updated, depth = [], [], [], []
    for i in ids:
        cp, _, _, layer, s, k = source.tags[i]
        role, anchor, before, _, (prev, _), _ = bank[cp, layer]
        assert k == role and np.linalg.norm(anchor - source.feat[i, :2]) < 0.0001
        f, raw, end = new[cp, s, k]

        def register(arc, placement, f=f, k=k):
            scale, dx, dy = placement[:3]
            feature = np.array(f, dtype=float)
            feature[:4] *= scale
            feature[:2] += [dx, dy]
            return feature, samples(place_arc(arc, placement), feature[:2], k)[1]

        a, b = positions[chr(cp)]
        body_f, form = register(raw, a)
        end_f, final = register(end, b)
        curves.append([samples(before, anchor, k)[1], samples(prev, anchor, k)[1], form, final])
        body.append(body_f)
        updated.append(end_f)
        depth.append(f[2])
    x = np.array(curves)
    u, v = source.feat[ids], np.stack(updated)
    t = g[ref]
    tags = np.c_[
        source.tags[ids, 0], np.full(len(ids), j), source.kind[ids], source.tags[ids, 4], ids, ref
    ]
    metrics = {}
    for method, p, f in zip(
        METHODS, x.transpose(1, 0, 2, 3), (u, u, np.stack(body), v), strict=True
    ):
        values = measurements(p, f, goal[ref], t, tags[:, 2])
        metrics[method] = np.c_[
            values, abs(f[:, 3] - t[:, 3]), np.linalg.norm(f[:, :2] - t[:, :2], axis=1)
        ]
    depths = np.c_[u[:, 2], np.array(depth), t[:, 2]]
    return dict(tags=tags, depths=depths, **metrics), dict(
        draft=draft,
        brush=brush,
        prior=facts["sha"],
        frame=frame,
        layout=hash_of(folder / (name + ".frame.json")),
    )


def stamp(scores, mask, ci=False):
    tags = scores["tags"][mask]
    depth = scores["depths"][mask]
    q = tags[:, 2].astype(int)
    n = np.bincount(q, minlength=4)
    out = dict(
        n=len(tags),
        chars=len(np.unique(tags[:, 0])),
        counts=n.tolist(),
        sameDepth=int((depth[:, 0] == depth[:, 1]).sum()),
    )
    for k in METHODS:
        a = scores[k][mask]
        mean = np.stack([a[q == i].mean(0) for i in range(4)])
        out[k] = dict(
            mean=round(float(mean[:, 0].mean()), 6),
            **{field: mean[:, i].round(6).tolist() for i, field in enumerate(FIELDS + EXTRA)},
        )
    a, b = (scores[k][mask] for k in ("practice", "combined"))
    gain = a[:, 0] - b[:, 0]
    for category, cond in [
        ("closer", gain > 0.0001),
        ("farther", gain < -0.0001),
        ("tied", abs(gain) <= 0.0001),
    ]:
        out[category] = np.bincount(q[cond], minlength=4).tolist()
    if ci:
        out["gain95"] = resample(tags, a, b)
    print(len(tags), out["chars"], n, [out[k]["mean"] for k in METHODS])
    print("   ", *[np.round(out[k]["arc"], 2) for k in METHODS], flush=True)
    return out


def sheet(a, pick):
    valid = (a[:, 1] > 0) & pick
    x = a[valid, 2:].reshape(-1, 3, len(PRINTS))
    out = dict(n=int(pick.sum()), present=len(x))
    for k, p in zip(("original", "body", "combined"), x.transpose(1, 0, 2), strict=True):
        out[k] = dict(zip(PRINTS, p.mean(0).round(7).tolist()))
    out["lost"] = int((x[:, 0, 1] > x[:, 2, 1]).sum())
    out["gained"] = int((x[:, 0, 1] < x[:, 2, 1]).sum())
    return out


def run(o):
    base = o.root / "nibs/press"
    folder = base / o.dest
    source = Cast(o.root / "nibs/wide")
    with np.load(o.root / "nibs/practice/wide.npz") as f:
        frozen = f["tags"]
        frozen = frozen[frozen[:, 1] < 4]
    pilot = selected()
    if (base / "pilot.txt").is_file():
        assert (base / "pilot.txt").read_text().strip() == pilot
    cases, faces = [], {}
    for j in range(4):
        name = FONTS[j][0]
        print(name, flush=True)
        scores, hashes = compare(o.root, folder, source, j, frozen)
        np.savez(folder / (name + "-metrics.npz"), **scores)
        cases.append(scores)
        faces[name] = dict(traces=hashes, ends=stamp(scores, slice(None), True))
    all_data = {k: np.concatenate([a[k] for a in cases]) for k in cases[0]}
    tags, d = all_data["tags"], all_data["depths"]
    assert len(tags) == 48674 and np.array_equal(tags[:, :3], frozen[:, :3])
    np.savez(folder / "metrics.npz", **all_data)
    summary = dict(
        roles=ROLES,
        baseline="practice",
        method="combined",
        faces=faces,
        pilot=pilot,
        all=stamp(all_data, slice(None), True),
        commonDepth=stamp(all_data, (d[:, 0] == d[:, 1]) & (d[:, 1] == d[:, 2]), True),
        outsidePilot=stamp(all_data, ~np.isin(tags[:, 0], list(map(ord, pilot))), True),
        regular=stamp(all_data, tags[:, 1] < 2, True),
        bold=stamp(all_data, tags[:, 1] >= 2, True),
    )
    (folder / "ends.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )
    if o.ends_only:
        return
    for name, item in faces.items():
        checks = json.loads((folder / (name + "-placed-audit.json")).read_text())
        a = np.load(folder / (name + "-placed-prints.npy"))
        assert checks["frame"] == item["traces"]["frame"]
        assert (
            len(a) == checks["count"] == 10049
            and sum(checks["attempts"].values()) == item["traces"]["brush"]["total"]
        )
        wide = np.isin(a[:, 0], list(map(ord, CHARS["extra"])))
        assert int(wide.sum()) == len(CHARS["extra"]) - 1
        summary_wide = sheet(a, wide)
        prior = np.load(base / (name + "-prior.npy"))
        assert np.array_equal(prior[:, :2], a[wide, :2])
        z = prior[prior[:, 1] > 0]
        summary_wide["practice"] = dict(zip(PRINTS, z[:, 2:7].mean(0).round(7).tolist()))
        summary_wide["priorOverflow"] = int((z[:, -1] < 0).sum())
        item.update(audit=checks, proofs=sheet(a, np.ones(len(a), dtype=bool)), extra=summary_wide)
        print(name, item["extra"])
    summary["weights"] = hash_of(base / "attention/model.safetensors")
    (folder / "report.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dest", default="column")
    p.add_argument("--ends-only", action="store_true")
    run(p.parse_args())

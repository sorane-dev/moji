"""Score the imported-font trial from sealed decisions and native outlines.

The 633 codepoints were fixed before the local-font pass. They are distinct
from the card, but part of previous development benchmarks. No claim of an
untouched character set, independent families, or reader preference.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from sources import ROOT, hash_of
from tip_compare import match
from tip_editor_score import samples
from tip_joint_breadth import measure, STATIONS
from tip_joint_score import events, compare, signature, TOLERANCE, ANGLE
from tip_press_audit import place_arc
from tip_practice_eval import measurements, ROLES

ARMS = ("KAGE", "pressure", "edge")
FIELDS = (
    "arc",
    "offset",
    "area",
    "width",
    "change",
    "sequence",
    "hits",
    "ref",
    "drawn",
)


def load_targets(base, policy, name, sha):
    log = json.loads((base / (name + ".json")).read_text())
    data = base / (name + ".f32")
    angles = base / (name + ".turns.json")
    assert (
        log["reader"] == policy["worker"]
        and log["finder"] == policy["modules"]["finder"]
    )
    assert (
        log["sha"] == sha
        and log["archive"] == hash_of(data)
        and log["turns"] == hash_of(angles)
    )
    a = np.fromfile(data, dtype="<f4").reshape(-1, 206)
    turns = json.loads(angles.read_text())
    assert len(a) == len(turns)
    return (
        log,
        a[:, [0, 2, 1]].astype(np.int32),
        a[:, 4:12],
        a[:, 12:].reshape(-1, 97, 2),
        turns,
    )


def trace(f, curve, place, k, expected):
    s, x, y = place[:3]
    body = np.array(f, float)
    body[:4] *= s
    body[:2] += [x, y]
    arc = samples(place_arc(curve, place), body[:2], k)[1]
    corners = events(curve)
    angle = [
        float(signature(expected) == signature(corners)),
        compare(expected, corners),
        len(expected),
        len(corners),
    ]
    return body, arc, angle


def visit(base, spec, doc, item):
    name, group, sans, sha = item
    facts = json.loads((base / (name + ".draft.json")).read_text())
    assert (
        facts["name"] == name
        and facts["sha"] == sha
        and facts["plan"] == hash_of(base / "plan.json")
    )
    record = dict(group=group, hand=facts)
    if "rejected" in facts:
        return record, None
    log, rows, g, goal, turns = load_targets(base, doc, name, sha)
    paper = base / (name + ".draft")
    assert (
        hash_of(paper) == facts["archive"]
        and facts["policy"]["sans"] == sans == log["sans"]
    )
    raw = [json.loads(line) for line in paper.read_text().splitlines()]
    assert [r[0] for r in raw] == spec["letters"]
    items = [(ord(c), a, b, cut) for c, a, b, cuts in raw for cut in cuts]
    label = np.array([[cp, q[0], q[1]] for cp, _, _, q in items])
    feat = np.array([q[2] for _, _, _, q in items])
    src, ref, _ = match(label, feat, rows, g)
    out = [[] for _ in ARMS]
    ids = []
    for i, j in zip(src, ref, strict=True):
        cp, a, b, (s, k, f, old, v, raw, p, q, program, *extra) = items[i]
        if doc["schema"] == 2:
            prev, origin = extra
        else:
            assert not extra
            prev, origin = v, raw
        ids.append([cp, s, k, p is not None, q is not None, program])
        expected = turns[j]
        out[0].append(trace(f, old, [1, 0, 0], k, expected))
        out[1].append(trace(prev, p or origin, a, k, expected))
        out[2].append(trace(v, q or raw, b, k, expected))
    tags = np.asarray(ids, dtype=int)
    role = tags[:, 2]
    values = []
    for paths in out:
        f, ink, angles = (np.array(col) for col in zip(*paths, strict=True))
        m = measurements(ink, f, goal[ref], g[ref], role)
        widths = measure(ink, goal[ref])
        values.append(np.c_[m[:, :3], widths[:, :2], angles])
    record.update(
        detected=dict(
            glyphs=log["glyphs"],
            active=log["active"],
            lost=log["skipped"],
            candidates=len(rows),
            slots=len(items),
        )
    )
    return record, (tags, np.stack(values, axis=1))


def rounded(z):
    return round(float(z), 6)


def describe(tags, values, arms=ARMS):
    changes = []
    report = dict(
        ends=len(tags), letters=len(set(tags[:, 0])), active=tags[:, 3:].sum(0).tolist()
    )
    groups = {}
    means = np.zeros(len(arms))
    for k, role in enumerate(ROLES):
        m = tags[:, 2] == k
        if not m.any():
            # Never assign zero error to an unobserved role.
            groups[role] = {"n": 0}
            continue
        part = dict(n=int(m.sum()), active=tags[m, 3:].sum(0).tolist())
        averages = values[m].mean(0)
        means += averages[:, 0] / len(ROLES)
        for name, v in zip(arms, averages, strict=True):
            useful = [0, 1, 5] + ([2] if k == 0 else [3, 4] if k in {1, 2} else [])
            part[name] = {FIELDS[i]: rounded(v[i]) for i in useful}
            part[name]["F1"] = rounded(2 * v[6] / (v[7] + v[8])) if v[7] + v[8] else 1.0
        groups[role] = part
        changes.append(averages[2, 0] - averages[1, 0])
    delta = values[:, 2, 0] - values[:, 1, 0]
    win, loss = int((delta < -1.0e-6).sum()), int((delta > 1.0e-6).sum())
    report.update(
        mean=dict(zip(arms, map(rounded, means), strict=True)),
        delta=rounded(np.mean(changes)),
        outcome=[win, loss, len(tags) - win - loss],
        roles=groups,
    )
    if len(changes) != len(ROLES):
        # Publish the observed subgroups, and do not silently rank a
        # three-role average alongside four-role scores.
        report["mean"] = {name: None for name in arms}
        report["delta"] = None
    return report


def cluster(tags, values):
    # Character bootstrap. All type cuts and all of the character's
    # locations move together. Uncertainty over other fonts is not covered.
    cp, inv = np.unique(tags[:, 0], return_inverse=True)
    scored = values[:, 2, 0] - values[:, 1, 0]
    counts = np.zeros((len(cp), 4))
    diff = counts.copy()
    np.add.at(counts, (inv, tags[:, 2]), 1.0)
    np.add.at(diff, (inv, tags[:, 2]), scored)
    rng = np.random.default_rng(3846)
    draws = rng.multinomial(len(cp), np.full(len(cp), 1 / len(cp)), size=2000)
    sample = (draws @ diff) / (draws @ counts)
    return [rounded(t) for t in np.quantile(sample.mean(1), [0.025, 0.975])]


def run(base, out):
    doc = json.loads((base / "plan.json").read_text())
    jobs = json.loads((base / "inputs.json").read_text())
    archive = {}
    groups = {}
    for item in doc["sources"]:
        name, group, *_ = item
        record, scores = visit(base, jobs, doc, item)
        if scores is not None:
            for key in ("all", group):
                groups.setdefault(key, []).append(scores)
            record["result"] = describe(*scores, arms=doc["arms"])
            v = record["result"]
            print(
                name,
                v["ends"],
                *(None if x is None else round(x, 3) for x in v["mean"].values()),
                v["delta"],
                flush=True,
            )
        else:
            print(name, "rejected", record["hand"]["reason"])
        archive[name] = record
    summary = {}
    for group, r in groups.items():
        tags, values = (np.concatenate(col) for col in zip(*r, strict=True))
        result = describe(tags, values, arms=doc["arms"])
        assert result["delta"] is not None, "pooled role missing"
        result["characters95"] = cluster(tags, values)
        summary[group] = result
        print(group, result["mean"], result["characters95"])
    report = dict(
        plan=doc,
        id=hash_of(base / "plan.json"),
        angle=ANGLE,
        window=TOLERANCE,
        stations=STATIONS,
        groups=summary,
        faces=archive,
    )
    out.write_text(
        json.dumps(report, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "nibs/visiting")
    p.add_argument("--out", type=Path)
    o = p.parse_args()
    run(o.folder, o.out or o.folder / "report.json")

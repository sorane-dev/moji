"""Shortlist one draft per glyph for *independent* testing, never promotion.

The native repair decision is recorded as-is. The additional queue is for
a reviewer and does not confer a new status on the glyph.
"""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from hashlib import sha256

import numpy as np

from .probe import LAB, CATALOG, DEFAULT
from .propose import replace
from .signals import Cases, single, summary, PROFILES, MODES

STATUS = {"high_confidence": 2, "needs_review": 1, "abstain": 0}


def control(t, r, v, db):
    assert r["gj"] == t["gj"] and len(v) == len(t["edits"]) + 1
    j = db.lookup[r["gj"]]
    for h, label in enumerate(PROFILES):
        for m, mode in enumerate(MODES[:-1]):
            a, _ = db.get(j, label, mode)
            values = summary(a) + [
                a["topology"]["cc_diff"],
                a.get("declared"),
                a.get("proximity"),
                a["ink"],
                a["iou"],
                a["soft"],
                a["counters"],
            ]
            for k, s in enumerate(values):
                if s is not None:
                    assert abs(s - v[0, h, m, k]) < 1e-12, (r["gj"], h, m, k, s, v[0, h, m, k])


def evaluate(t, r, v, db, *, retain=False, select=None):
    ai = dict(r["judge"])
    orig = ai[0]
    b = v[0]
    before = b[:, :, :3].sum(2)
    options = []
    for i, m in r["judge"][1:]:
        a = v[i]
        if not m["complete"] or STATUS[m["status"]] < STATUS[orig["status"]]:
            continue
        if any(m[k] > orig[k] for k in ("declared", "gaps", "counter_loss")):
            continue
        if m["score"] < orig["score"] - 0.0005 or m["iou"] < orig["iou"] - 0.001:
            continue
        if m["chamfer"] > orig["chamfer"] + 0.025:
            continue
        if m["ink"] > max(0.54, orig["ink"] + 0.005):
            continue
        if any(m["topology"][k] > q for k, q in orig["topology"].items()):
            continue
        if orig["status"] == "high_confidence" and (
            m["missing"] > max(16, orig["missing"]) or m["added"] > max(20, orig["added"])
        ):
            continue
        assert not np.any(a[:, :, :3] > b[:, :, :3])
        if np.any(a[:, :, 4:6] > b[:, :, 4:6]):
            continue
        if np.min(a[1, :, 7] - b[1, :, 7]) < -0.001:
            continue
        if (
            np.any((b[:, :, 9] > 0) & (a[:, :, 9] == 0))
            and db.current[db.lookup[t["gj"]]]["ref_counters"] > 0
        ):
            continue
        diff = before - a[:, :, :3].sum(2)
        if t["group"] == "weight-change":
            prev = db.current[db.lookup[t["gj"]]]["was"]["profiles"]
            first = np.array([sum(summary(q["review"])) for q in prev[:3]])
            focus = before[:3, 0] > first
            if not np.all(diff[:3][focus] > 0):
                continue
        elif t["group"] == "regular":
            if not diff[1, 0] or not diff[1, 2]:
                continue
        elif t["group"] == "export-only":
            if not diff[1, 2:].sum():
                continue
        elif not np.any(np.all(diff[:3] > 0, axis=1)):
            continue
        edit = t["edits"][i - 1]
        step = float(np.linalg.norm(edit["shift"]))
        # Prefer the current policy's accepted corrections. When tied, prefer
        # fixes across both physical output formats, then the smallest edit.
        key = (m["accept"], diff[:3, 2:].sum(), diff[:3].sum(), -step, m["score"], -i)
        options.append((key, i))
    winner = max(options)[1] if options else None
    if select is not None:
        assert select in dict((i, key) for key, i in options)
        winner = select
    return dict(
        gj=t["gj"],
        group=t["group"],
        tested=len(v) - 1,
        monotone=len(ai) - 1,
        native=sum(m["accept"] for i, m in r["judge"][1:]),
        shortlist=len(options),
        baseline=orig,
        selected=winner,
        **(dict(order=[i for key, i in sorted(options, reverse=True)]) if retain else {}),
        **(
            dict(
                edit=t["edits"][winner - 1],
                judge=ai[winner],
                before=v[0].tolist(),
                after=v[winner].tolist(),
            )
            if winner is not None
            else {}
        ),
    )


def run(o):
    folder = LAB / "proposals" / o.run
    db = Cases()
    catalog = single(o.repo / CATALOG)
    entries = {a["figure_name"]: a for a in catalog["items"]}
    stats = Counter()
    chosen = []
    with (folder / "runs.jsonl").open() as feed:
        for t, raw in zip(single(folder / "input.json"), feed, strict=True):
            r = json.loads(raw)
            v = np.asarray(r["values"])
            control(t, r, v, db)
            a = evaluate(t, r, v, db)
            chosen.append(a)
            stats[a["group"], "tested"] += 1
            if a["selected"] is None:
                continue
            key = a["gj"]
            entry = entries[key]
            assert sha256(entry["kage"].encode()).hexdigest() == t["before"]
            entry["kage"] = replace(entry["kage"], a["edit"])
            stats[a["group"], "shortlisted"] += 1
            if a["judge"]["accept"]:
                stats[a["group"], "native"] += 1
            print(key, a["edit"], a["judge"]["accept"])
    # Only the CLI reader uses the private shadow catalog. It has no updated
    # quality/review metadata and must never be served as an editor catalog.
    (folder / "shadow.json").write_text(
        json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    (folder / "chosen.json").write_text(json.dumps(chosen, separators=(",", ":")) + "\n")
    print(stats)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    run(p.parse_args())

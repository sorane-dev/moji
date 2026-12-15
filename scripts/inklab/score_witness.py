"""Evaluate preselected restoration decisions and the priority list for review.

Only this phase may read the sealed third-party retrieval outcomes and
actual target metrics. A flag reflects machine evidence; it is not an error
label supplied by a calligrapher.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np

from metrics import interval
from pieces_data import STYLES
from score_loops import draws
from solo_route import read
from sources import ROOT, hash_of
from witness_policy import observations

FIELDS = (
    "iou",
    "gap_error",
    "area_pp",
    "retrieve",
    "right",
    "merged",
    "split",
    "lost",
    "lost_counter",
)
METHODS = ("front", "vote")
INDEX = {k: i for i, k in enumerate(FIELDS)}


def utility(a):
    return a[..., 0] - 0.12 * a[..., 1] - 0.007 * a[..., 2]


def realize(choices, paired):
    return np.where(choices[..., None], paired[:, :, 1], paired[:, :, 0])


def summarize(values):
    x = values.mean((0, 1))
    return dict(utility=float(utility(x)), **dict(zip(FIELDS, x.tolist(), strict=True)))


def gain(a, b):
    def series(change):
        d = change.mean(0)
        return dict(mean=float(d.mean()), ci=interval(d))

    return dict(
        utility=series(utility(a) - utility(b)),
        **{k: series(a[..., i] - b[..., i]) for i, k in enumerate(FIELDS[:5])},
    )


def order(values, priority):
    flag = 1 - values[:, :, INDEX["retrieve"]]
    severe = values[:, :, 0] < 0.40
    issue = values[:, :, 1]
    ranked = np.argsort(-priority, axis=1, kind="stable")
    by_budget = {}
    for percent in [10, 20]:
        included = np.zeros_like(flag, dtype=bool)
        for cut in range(len(values)):
            included[cut, ranked[cut, : int(len(flag[cut]) * percent / 100 + 0.5)]] = True

        def take(x):
            return dict(
                total=int(x.sum()),
                found=int(x[included].sum()),
                recall=float(x[included].sum() / max(1, x.sum())),
                precision=float(x[included].mean()),
            )

        by_budget[str(percent)] = dict(
            inspected=int(included.sum()),
            mismatch=take(flag),
            gap=take(issue),
            low_overlap=take(severe),
            mean_iou=float(values[..., 0][included].mean()),
        )
    return by_budget


def check(root, src, out):
    entry = read(out / "decision.json")
    file = out / "decision.npz"
    assert entry["selection"] == hash_of(out / "selection.json")
    pick = read(out / "selection.json")
    tag = entry["chosen"]
    assert tag == pick["chosen"] and tag == max(
        pick["trials"], key=lambda k: pick["rank"][k]["score"]
    )
    assert hash_of(file) == entry["output"]
    with np.load(file) as z:
        pred = dict(z)
    meta, ids, x, studies = observations(root, src, "test", pick["model"] is not None)
    assert np.array_equal(pred["index"], ids) and meta["sha"] == entry["test"]
    assert meta.get("detector", {}).get("sha") == entry["comparison"]
    origin = root / "solo-mix"
    note = read(origin / "summary.json")
    assert read(origin / "route.json")["setting"]["method"] == "vote"
    table = []
    actual = []
    provenance = {}
    for k, s in enumerate(studies):
        dest = out / s.style
        ref = dest / "manifest.json"
        assert entry["fonts"][s.style] == hash_of(ref)
        letters = read(ref)
        assert letters["chars"] == s.chars and letters["decision"] == entry["output"]
        available, image = draws(dest, letters, "checked")
        assert available.all()
        take = pred[tag][k]
        result = s.all.copy()
        result[ids[take]] = s.drafts["vote"][take]
        assert np.array_equal(image, result)
        path = origin / s.style / "audit.npz"
        source = hash_of(path)
        assert note["style"][s.style]["audit"] == source
        provenance[s.style] = source
        with np.load(path) as a:
            assert np.array_equal(a["index"], ids)
            actual.append(a["chosen"][ids])
            table.append(
                np.stack([np.stack([a[name + "_" + f] for f in FIELDS], -1) for name in METHODS])
            )
    pair = np.stack(table).transpose(0, 2, 1, 3)
    base = np.stack(actual)
    ref = realize(base, pair)
    old = note["group"]["all"]
    portion = len(ids) / old["chars"]
    used = pred[tag]
    oracle = utility(pair).argmax(2) > 0
    records = {}
    queue = {}
    for method, rule in [
        ("old", base),
        *((key, pred[key]) for key in pick["trials"]),
        ("oracle", oracle),
    ]:
        assert rule.shape == base.shape
        values = realize(rule, pair)
        eligible = summarize(values)
        g = gain(values, ref)
        total = {
            key: float(
                old["scores"]["named"][key] + portion * (eligible[key] - summarize(ref)[key])
            )
            for key in FIELDS
        }
        choices = dict(
            recovered=int(rule.sum()),
            different=int((base != rule).sum()),
            per_style=rule.sum(1).tolist(),
            changed_letters=int((base != rule).any(0).sum()),
        )
        records[method] = dict(choices=choices, eligible=eligible, all=total, paired=g)
        if method in pick["trials"]:
            records[method]["priority"] = order(values, -pred[method + "_value"])
            # Also rank the *same* already published glyphs, regardless of
            # the success of the new route. All methods have the same cases.
            rating = pred[method + "_each"]
            low = np.where(base, rating[:, :, 1], rating[:, :, 0])
            queue[method] = order(ref, -low)
        print(
            "report",
            method,
            choices["different"],
            *(round(eligible[k], 5) for k in ("iou", "retrieve", "gap_error", "utility")),
            flush=True,
        )
    # Contrast the prospective review score with blind disagreement and
    # simple contour density on exactly the same old 117 retained positions
    # plus all the other eligible drawings. The extra cut has its own set.
    queue["difference"] = order(ref, -x["pairs"][:, :, 0, 0, 3])
    queue["ink"] = order(ref, np.where(base, x["primary"][:, :, -21], x["primary"][:, :, -28]))
    for k, r in queue.items():
        print("review", k, r["20"]["mismatch"], flush=True)
    names = np.array(list(meta["letters"]))
    options = realize(used, pair)
    diagnostics = {}
    for k, style in enumerate(STYLES):
        delta = utility(options[k]) - utility(ref[k])
        ranking = np.argsort(pred[tag + "_value"][k], kind="stable")
        diagnostics[style] = dict(
            changed="".join(names[base[k] != used[k]]),
            improved="".join(names[delta > 0.001]),
            lost="".join(names[delta < -0.001]),
            review="".join(names[ranking]),
            recovered="".join(names[used[k]]),
        )
    record = dict(
        eligible=len(ids),
        all=old["chars"],
        chosen=tag,
        study=hash_of(out / "decision.json"),
        audit=provenance,
        catalog=note["catalog"],
        letters=diagnostics,
        records=records,
        queue=queue,
    )
    (out / "summary.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--src", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    t = monotonic()
    check(a.root, a.src or a.root / "witness-input", a.out or a.root / "witness-mix")
    print(round(monotonic() - t, 1), "seconds")

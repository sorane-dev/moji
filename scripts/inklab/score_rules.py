"""Fixed-target evaluation of reference choice and design prediction."""

import argparse
import json
from pathlib import Path
import numpy as np

from kana_data import HIRA, KATA, KREF, OFFER, PANEL, QUERY, REF, index, positions
from kana_rules import TypeRules, groups, DISPLAY
from metrics import interval
from sources import ROOT

COUNTS = (1, 2, 4, 8, 16)


def measures(x, target, std):
    z = np.abs(x[..., :DISPLAY] - target[..., :DISPLAY]) / std[..., :DISPLAY]
    raw = x - target
    return {
        "mae": z.mean((-1, -2)),
        "hira": z[..., :19, :].mean((-1, -2)),
        "kata": z[..., 19:, :].mean((-1, -2)),
        "ink_pp": np.abs(np.exp(x[..., 0]) - np.exp(target[..., 0])).mean(-1) * 100,
        "center_em": np.linalg.norm(raw[..., 1:3], axis=-1).mean(-1) * 1000,
        "spread_pct": np.abs(raw[..., 3:5]).mean((-1, -2)) * 100,
        "length_pct": np.abs(raw[..., 6]).mean(-1) * 100,
        "contrast": np.abs(raw[..., 7]).mean(-1),
        "cross": np.abs(raw[..., 5]).mean(-1),
    }


def score(net, x, letters, blind=False):
    goal = index(QUERY)
    ink = x[:, index(letters)]
    # Two simple baselines. The arithmetic mean and the style shift
    # transferred to all kana, regardless of script.
    mu = net.mean[goal]
    if not letters:
        y = np.broadcast_to(mu, (len(x), *mu.shape))
    elif blind:
        y = mu + (ink - net.mean[index(letters)]).mean(1, keepdims=True)
    else:
        y, _ = net.estimate(ink, letters)
    assert not set(letters) & set(QUERY)
    return measures(y, x[:, goal], net.scale[goal])


def assess(root, sets=128, seed=191062):
    folder = root / "kana"
    rules = TypeRules.load(root)
    design = json.loads((folder / "design.json").read_text())
    raw = np.load(folder / "properties.npy")
    report = dict(query=QUERY, sets=sets, seed=seed, lists=design["orders"])
    labels = sum((PANEL[k] for k in ["val", "test", "final", "extra"]), [])
    idx = np.concatenate([positions(k) for k in ["val", "test", "final", "extra"]])
    x = raw[idx]
    cases = {"no_data": ""}
    for name, order in {
        **design["orders"],
        "fixed": KREF,
        "common": REF,
        "ordered": OFFER[16:],
        "mixed": "あいうえおアイウエオ川日きねシ井",
    }.items():
        for n in COUNTS:
            cases[name + "_" + str(n)] = order[:n]
    for n in (8, 16):
        cases["balanced_" + str(n)] = KREF[: n // 2] + KREF[8 : 8 + n // 2]
    cases.update(
        hiragana="".join(c for c in OFFER if c in HIRA),
        katakana="".join(c for c in OFFER if c in KATA),
        all_kana=OFFER[16:],
        full=OFFER,
    )
    arr = {name: score(rules, x, letters) for name, letters in cases.items()}
    for n in COUNTS:
        name = "all_" + str(n)
        arr["simple_" + str(n)] = score(rules, x, cases[name], True)
        arr["simplefixed_" + str(n)] = score(rules, x, KREF[:n], True)
    rng = np.random.default_rng(seed)
    random = {}
    for policy, pool in [("random", OFFER), ("rand_kana", OFFER[16:])]:
        lists = [
            "".join(rng.choice(list(pool), size=max(COUNTS), replace=False)) for _ in range(sets)
        ]
        for n in COUNTS:
            out = [score(rules, x, text[:n]) for text in lists]
            name = policy + "_" + str(n)
            table = {k: np.stack([v[k] for v in out]) for k in out[0]}
            random[name] = table["mae"]
            arr[name] = {k: v.mean(0) for k, v in table.items()}
    report["cases"] = cases
    for group in ("val", "test", "final", "extra"):
        indices = [labels.index(s) for s in PANEL[group]]
        pack = groups(PANEL[group])

        def bygroup(y):
            vals = y[..., indices]
            return np.stack([vals[..., g].mean(-1) for g in pack], -1)

        def combine(y):
            col = bygroup(y)
            return dict(mean=float(np.mean(col)), ci=interval(col), n=len(col))

        stats = {name: {s: combine(v) for s, v in row.items()} for name, row in arr.items()}
        contrast = {}
        for n in COUNTS:
            for a, b in [
                ("all", "fixed"),
                ("all", "random"),
                ("all", "rand_kana"),
                ("all", "common"),
                ("all", "simple"),
                ("fixed", "simplefixed"),
                ("kana", "rand_kana"),
            ]:
                lhs, rhs = [t + "_" + str(n) for t in (a, b)]
                diff = {k: combine(arr[lhs][k] - arr[rhs][k]) for k in arr[lhs]}
                if rhs in random:
                    diff["rank"] = float(
                        (bygroup(random[rhs]).mean(-1) < stats[lhs]["mae"]["mean"]).mean()
                    )
                contrast[lhs + " vs " + rhs] = diff
        for lhs, rhs in [
            ("all_4", "common_16"),
            ("all_1", "common_16"),
            ("fixed_16", "common_16"),
            ("full", "all_16"),
            ("hiragana", "katakana"),
        ]:
            contrast[lhs + " vs " + rhs] = {k: combine(arr[lhs][k] - arr[rhs][k]) for k in arr[lhs]}
        report[group] = dict(
            methods=stats,
            difference=contrast,
            faces={
                name: {k: float(row["mae"][labels.index(name)]) for k, row in arr.items()}
                for name in PANEL[group]
            },
        )
        print(group, "mean standardized MAE; no data", round(stats["no_data"]["mae"]["mean"], 4))
        for n in COUNTS:
            print(
                n,
                *(
                    k + "=" + str(round(stats[k + "_" + str(n)]["mae"]["mean"], 4))
                    for k in [
                        "all",
                        "kana",
                        "kanji",
                        "common",
                        "fixed",
                        "simple",
                        "random",
                        "rand_kana",
                    ]
                ),
            )
    (folder / "rules-test.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    assess(**vars(p.parse_args()))

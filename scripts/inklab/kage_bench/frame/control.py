"""Compare independent safety selections. Every rejected site scores the original.

Reconstruct all ordinary-weight glyph keys against the full-volume audit,
then estimate distances on the held-out MJ labels. A sample containing
several tips of one glyph is resampled as one unit.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from sources import hash_of

from ..finish.volume import ROLES, check, read, store
from .pairs import SPLITS
from .teacher import HOME


def verify(folder, root):
    path = folder / "control-stamps.jsonl"
    known = read(HOME / "sources.json")
    checks = {}
    for c, name, stamps in map(json.loads, path.open()):
        check(
            known.get(c) == name and name not in checks, "different or duplicate root"
        )
        checks[name] = stamps
    check(len(checks) == len(known) > 0, "incomplete sample")
    report = {"roots": len(known), "stamp": hash_of(path), "drawings": {}}
    for key in sorted(next(iter(checks.values()))):
        log = root / "audit/next" / key / "quality_stamps.json"
        audit = read(log)
        for name, row in checks.items():
            check(audit.get(name) == row[key], f"wrong native layer {name}/{key}")
        report["drawings"][key] = hash_of(log)
    return report


def reviewed(root, policy):
    path = root / "plans" / policy
    selected = read(path.with_suffix(".json"))
    proof = read(path.with_name(path.name + "-check.json"))
    expected = hash_of(path.with_suffix(".json"))
    check(expected == proof["sha256"] and proof["verified"], "plan not checked")
    extra = read(path.parent / "grids" / (path.name + ".json"))
    check(
        not extra["names"] and not any(v["added"] for v in extra["checks"]),
        "independent grid failed",
    )
    return set(selected["allow"]), expected


def resample(keys, k, dist):
    _, cl = np.unique(keys, return_inverse=True)
    n = int(cl.max()) + 1
    nr = int(k.max()) + 1
    count = np.bincount(cl * nr + k, minlength=n * nr).reshape(n, nr)
    total = np.bincount(cl * nr + k, weights=dist, minlength=n * nr).reshape(n, nr)
    rng = np.random.default_rng(476)
    z = []
    for _ in range(40):
        take = rng.integers(0, n, size=(50, n))
        a = count[take].sum(1)
        b = total[take].sum(1)
        valid = np.all(a > 0, axis=1)
        z.extend((b[valid] / a[valid]).mean(1).tolist())
    return np.quantile(z, [0.025, 0.975]).tolist()


def measure(chars, k, roles, original, hold1, hold2):
    check(np.isfinite(original).all(), "nonfinite distances")
    d = original.copy()
    d[~hold1, 1] = d[~hold1, 0]
    d[~hold2, 2] = d[~hold2, 0]

    def record(use):
        a = d[use]
        delta = a[:, 2] - a[:, 0]
        return {
            "sites": len(a),
            "means": a.mean(0).tolist(),
            "better": int((delta < -1e-7).sum()),
            "worse": int((delta > 1e-7).sum()),
            "same": int((np.abs(delta) <= 1e-7).sum()),
        }

    all_rows = {name: record(k == i) for i, name in enumerate(roles)}
    return {
        "characters": len(set(chars)),
        "sites": len(chars),
        "differentPolicy": int((hold1 != hold2).sum()),
        "perRole": all_rows,
        "total": record(np.ones(len(chars), bool)),
        "macro": np.array([v["means"] for v in all_rows.values()]).mean(0).tolist(),
        "fixedMinusContext95": resample(chars, k, d[:, 1] - d[:, 2]),
        "originalMinusContext95": resample(chars, k, d[:, 0] - d[:, 2]),
    }


def summarize(root, stamps, terminals, frames):
    out = {
        "readback": verify(stamps, root),
        "columns": ["original", "median", "context"],
        "hashes": {},
        "results": {},
    }
    names = read(HOME / "sources.json")

    def access(rule):
        keep, digest = reviewed(root, rule)
        out["hashes"][rule] = digest
        return keep

    fixed = access("fixed/book-fixed")
    pen = access(terminals + "/book")
    feet = access("frame/book-frame")
    flat = access("frame/wide-frame")
    constant = access("frame-fixed/book-frame-fixed") if frames else None
    with np.load(HOME / "measured.npz") as z:
        data = dict(z)
    for split in ("test", "extra"):
        result = out["results"][split] = {}
        path = root / "volumes/ends" / (split + "-scores.jsonl")
        out["hashes"][path.name] = hash_of(path)
        rows = [r for r in map(json.loads, path.open()) if r[1] == r[4] == 0]
        chars = np.array([r[0] for r in rows])
        role = np.array([r[3] for r in rows])
        raw = np.array([np.asarray(r[-1])[:3, 0] for r in rows])

        def mask(letters, plan):
            return np.asarray([names[c] in plan for c in letters])

        result["terminals"] = measure(
            chars, role, ROLES, raw, mask(chars, fixed), mask(chars, pen)
        )
        for hand, label, guard in [(1, "rounded", feet), (3, "flat", flat)]:
            ok = (data["k"] == SPLITS.index(split)) & (data["h"] == hand)
            chars = data["c"][ok]
            original = data["base"][ok, None]
            curves = np.concatenate((original, data["proof"][ok]), axis=1)
            raw = np.abs(data["target"][ok, None] - curves).mean((2, 3))
            # Label the matched-mask comparison explicitly. Only the Book control
            # has its own font export and a separate safety plan, when supplied.
            use = constant if hand == 1 and frames else guard
            item = measure(
                chars,
                np.zeros(len(chars), int),
                ["pair"],
                raw,
                mask(chars, use),
                mask(chars, guard),
            )
            item["fixedOwnPlan"] = use is not guard
            result[label] = item
        for k, v in result.items():
            print(
                split,
                k,
                v["sites"],
                np.round(v["macro"], 3),
                np.round(v["fixedMinusContext95"], 3),
            )
    out["hashes"]["frame"] = hash_of(HOME / "measured.npz")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--stamps", type=Path, default=HOME)
    p.add_argument("--terminals", choices=("proof", "family"), default="proof")
    p.add_argument("--separate-frames", action="store_true")
    args = p.parse_args()
    store(
        args.out,
        summarize(args.root, args.stamps, args.terminals, args.separate_frames),
    )

"""Does the definition inferred from one face also work in a second face?

Fit on Shippori only. No full KAGE root, Sans mask or held-out character
identity may guide the search. Evaluate the two styles from the SAME
program. The explicit KAGE reference labels below are read after generation.
"""

import json
from argparse import ArgumentParser
from hashlib import sha256

import cv2
import numpy as np
from sources import hash_of

from . import HOME
from .compositor import METHODS, printed, unseen
from .library import symbol
from .report import pair

FACES = {"shippori": 0, "noto": 0, "biz": 0, "sans": 1}


def read(path):
    return json.loads(path.read_bytes())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def names(group):
    truth = unseen(group)
    targets = {int(t[0]) for t in truth}
    meta = {}
    with (HOME / "source/index.jsonl").open() as f:
        for i, text in enumerate(f):
            if i in targets:
                label, _, (_, names) = json.loads(text)
                meta[i] = (label, names)
    canonical = []
    for i, c, axis, rev, first, second in truth:
        name, parts = meta[i]
        a, b = parts[::-1] if rev else parts
        check(
            name == "u" + format(c, "x")
            and [symbol(a), symbol(b)] == [chr(first), chr(second)],
            "bad structural target",
        )
        canonical.append(("tb" if axis else "lr", a, b))
    return truth[:, 1], canonical


def codes(draft):
    if draft is None:
        return ("--", "-", "-")
    return (draft["id"].split("-")[0], *[v["name"] for v in draft["parts"]])


def keys(q):
    return q[0], symbol(q[1]), symbol(q[2])


def same_shape(predicted, truth):
    return keys(predicted) == keys(truth)


def structure(truth, candidates, record):
    winner = record["choice"]
    proposal = winner["draft"] if winner else None
    predicted = codes(proposal)
    ranking = sorted(candidates, key=lambda q: -q["confidence"])
    exact = predicted == truth
    broad = same_shape(predicted, truth)
    if proposal:
        check(
            record["root"]
            == winner["kage"]
            == "$".join(
                "99:0:0:" + ":".join(map(str, v["rect"])) + ":" + v["name"]
                for v in proposal["parts"]
            ),
            "root substitution",
        )
        matches = [v for v in candidates if v["id"] == proposal["id"]]
        check(len(matches) == 1 and codes(matches[0]) == predicted, "foreign part")
    return {
        "offered": record["feasible"] > 0,
        "visiblePair": any(same_shape(codes(r), truth) for r in candidates),
        "beforeFitting": same_shape(codes(ranking[0]), truth) if ranking else False,
        "layout": predicted[0] == truth[0],
        "both": broad,
        "first": keys(predicted)[1] == keys(truth)[1],
        "second": keys(predicted)[2] == keys(truth)[2],
        "exactVariants": exact,
        "bothOrRunner": broad
        or bool(
            record.get("runner_up")
            and same_shape(codes(record["runner_up"]["draft"]), truth)
        ),
    }


def scoring(src, pred):
    # An unshifted comparison. Connectivity is deliberately strict, measured
    # at three ink levels. It is not a judgment of legibility or convention.
    def regions(ink, white):
        mask = np.pad(ink, 1)
        if white:
            mask = 1 - mask
        _, ids, stats, _ = cv2.connectedComponentsWithStats(
            mask, connectivity=4 if white else 8
        )
        sizes = stats[:, cv2.CC_STAT_AREA]
        sizes[0] = 0
        if white:
            sizes[ids[0, 0]] = 0
        return int((sizes >= 4).sum())

    r = {}
    for n in [128, 24]:

        def sub(v, n=n):
            return (
                v if n == 128 else cv2.resize(v, (n, n), interpolation=cv2.INTER_AREA)
            )

        p, t = sub(pred), sub(src)
        u = p >= 128
        v = t >= 128
        r["iou" + str(n)] = float((u & v).sum() / max(1, (u | v).sum()))
        if n == 128:
            changes = []
            for t0 in [77, 102, 128]:
                a, b = np.uint8(p >= t0), np.uint8(t >= t0)
                changes.append([regions(a, w) - regions(b, w) for w in (False, True)])
            mismatches = np.abs(np.asarray(changes))
            r["sameCounts"] = bool(np.all(mismatches == 0))
            r["sameInkAtHalf"] = changes[-1][0] == 0
            r["sameCountersAtHalf"] = changes[-1][1] == 0
            r["countError"] = float(mismatches.sum(1).mean())
    return r


def arrays(group, method, refs, expected, ink, canonical, trial=None):
    folder = HOME / "transcribe" / group
    output = folder / (trial or method)
    with (folder / (method + ".jsonl")).open() as f:
        inputs = list(map(json.loads, f))
    with (output / "drafts.jsonl").open() as f:
        rows = list(map(json.loads, f))
    pixels = np.memmap(output / "prints.bin", dtype=np.uint8, mode="r").reshape(
        -1, 2, 128, 128
    )
    reports = []
    for j, (e, x, q, pack, t, tiles) in enumerate(
        zip(expected, ink, rows, inputs, canonical, pixels, strict=True)
    ):
        check(
            pack["ink"] == q["ink"] == sha256(x.tobytes()).hexdigest()
            and int(e) == pack["omit"],
            "mixing proofs",
        )
        check(
            all(
                ord(symbol(v["name"])) != e for d in pack["drafts"] for v in d["parts"]
            ),
            "self reference",
        )
        check(
            q["review_only"] and q["proposed"] == len(pack["drafts"]),
            "unevaluated program",
        )
        row = structure(t, pack["drafts"], q)
        for style, col in FACES.items():
            values = scoring(refs[style][j], tiles[col])
            for k, v in values.items():
                row[style + "." + k] = v
        reports.append(row)
    matrix = {k: np.array([r[k] for r in reports]) for k in reports[0]}
    cardinality = np.array([[r["proposed"], r["feasible"], r["refined"]] for r in rows])
    names = ["proposed", "feasible", "refined"]
    summary = {k: int(c.sum()) for k, c in zip(names, cardinality.T, strict=True)}
    for tag in ("drafts.jsonl", "prints.bin"):
        summary[tag] = hash_of(output / tag)
    return matrix, summary


def regression(x, y, rng):
    z = y - x
    a = []
    for _ in range(40):
        ids = rng.integers(0, len(z), size=(100, len(z)))
        a.extend(z[ids].mean(1))
    lo, hi = np.quantile(a, [0.025, 0.975])
    return {
        "previous": float(x.mean()),
        "proposed": float(y.mean()),
        "higher": int((z > 1e-7).sum()),
        "lower": int((z < -1e-7).sum()),
        "mean": float(z.mean()),
        "ci95": [float(lo), float(hi)],
    }


def contrast(first, second, rng):
    result = {}
    for k, x in first.items():
        y = second[k]
        if x.dtype == bool:
            result[k] = pair(x[:, None], y[:, None], rng)
        else:
            result[k] = regression(x, y, rng)
    return result


def summarize(group):
    path = HOME / "transcribe" / group
    info = read(path / "manifest.json")
    check(
        info["reviewOnly"]
        and info["suite"] == group
        and info["masks"] == hash_of(path / "ink.bin")
        and info["source"] == hash_of(HOME / "teachers/shippori.npz"),
        "mismatched source",
    )
    expected, canonical = names(group)
    refs = {key: printed(expected, key) for key in FACES}
    ink = np.memmap(path / "ink.bin", dtype=np.uint8, mode="r").reshape(-1, 128, 128)
    check(np.array_equal(ink, refs["shippori"]), "unexpected source")
    values = {}
    readouts = {}
    for key in METHODS:
        check(
            info["methods"][key] == hash_of(path / (key + ".jsonl")), "different query"
        )
        matrix, readout = arrays(group, key, refs, expected, ink, canonical)
        np.savez_compressed(path / key / "scores.npz", codes=expected, **matrix)
        values[key] = matrix
        readouts[key] = readout
        print(
            group,
            key,
            readout["refined"],
            int(matrix["both"].sum()),
            matrix["sans.iou128"].mean(),
            flush=True,
        )
    report = {
        "suite": group,
        "total": len(expected),
        "source": info,
        "seed": 309,
        "parentBootstrap": 4000,
        "readouts": readouts,
        "comparison": contrast(*values.values(), np.random.default_rng(309)),
        "order": METHODS,
        "scope": "KAGE structural benchmark, explicit two-child roots, ordered Unicode stems and axis. Unseen pair, labels and library reused. Single input: Shippori. Gothic replay uses an unchanged root. No claim of shape identity or aesthetic preference.",
    }
    (path / "report.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = ArgumentParser(description=__doc__)
    p.add_argument("suite", choices=["val", "test", "extra"])
    summarize(p.parse_args().suite)

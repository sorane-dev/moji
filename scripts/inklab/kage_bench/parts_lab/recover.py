"""Check a second read of the original pixels, not of the first draft.

Compare inferred classes, named variants, and impressions on a different
style. Use every trial actually printable from a KAGE draft. Keep the
original prediction and a switchable alternate proof queue. A menu hit
is an upper bound, not an observed human choice.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.stats import binomtest
from sources import hash_of

from .compositor import printed
from .transfer import check, codes, contrast, keys, names, scoring


def stream(path):
    with path.open() as f:
        yield from map(json.loads, f)


def mark(labels, candidates):
    found = candidates[0] if candidates else None
    return {
        "available": bool(found),
        "both": bool(found and keys(found) == keys(labels)),
        "exact": found == labels,
        "unversioned": found == tuple(v.split("@")[0] for v in labels),
        "menu3": any(x and keys(x) == keys(labels) for x in candidates[:3]),
        "named3": labels in candidates[:3],
    }


def validate(code, first, entry, pool, pixels):
    actual = entry.get("pairs", [])
    check(first["omit"] == entry["omit"] == pool["omit"] == code, "bad source")
    old = first.get("trials") or []
    original = [codes(t["draft"]) for t in old]
    answers = []
    for k, (read, expected) in enumerate(zip(actual, pool["rank"], strict=True)):
        (axis, l, r), strength, a, b, x, y = expected
        check(
            read["axis"] == axis and read["scalars"] == [l, r] and code not in (l, r),
            "wrong class",
        )
        check(read["entries"] == [a, b] and read["starts"] == [x, y], "wrong division")
        check(abs(read["support"] - strength) < 1e-8, "different scores")
        t = read.get("trial")
        if k >= 3:
            check(not t, "unexpected fourth fit")
            continue
        if t:
            q = codes(t["draft"])
            check(q == ("tb" if axis else "lr", x["name"], y["name"]), "different form")
            check([ord(c) for c in keys(q)[1:]] == [l, r], "wrong variant class")
            check(
                t["kage"]
                == "$".join(
                    "99:0:0:" + ":".join(map(str, p["rect"])) + ":" + p["name"]
                    for p in t["draft"]["parts"]
                ),
                "substitution",
            )
            answers.append(q)
        else:
            answers.append(None)
    check(len(answers) <= 3, "too many fits")
    answers.extend([None] * (3 - len(answers)))
    check(
        all(
            bool(mask.any()) == (ans is not None)
            for ans, film in zip(answers, pixels, strict=True)
            for mask in film
        ),
        "missing print",
    )
    return original, answers


def replay(folder, g):
    root = folder / g
    manifest = json.loads((root / "pool.json").read_bytes())
    check(
        manifest["model"] == hash_of(folder / "coherence.json"), "wrong ranking weights"
    )
    cp, labels = names(g)
    films = np.memmap(root / "recovered.bin", dtype="u1", mode="r").reshape(
        -1, 3, 2, 128, 128
    )
    past = np.memmap(root / "batch.bin", dtype="u1", mode="r").reshape(-1, 2, 128, 128)
    older = stream(root / "batch.jsonl")
    stable = stream(root / "stable.jsonl")
    picks = stream(root / "pool.jsonl")
    replayed = stream(root / "recovered.jsonl")
    refs = [printed(cp, k) for k in ("shippori", "sans")]
    check(
        (folder.parent / "reader" / g / "ink.bin").read_bytes() == refs[0].tobytes(),
        "wrong ink",
    )
    before, after = [], []
    rank = Counter()
    examples = []
    watched = Counter()
    ready = Counter()
    total = 0
    only = []
    for i, (u, teacher, first, batch, found, raw, ink, old) in enumerate(
        zip(cp, labels, stable, older, replayed, picks, films, past, strict=True)
    ):
        total += 1
        ori, new = validate(u, first, found, raw, ink)
        check(
            [t["kage"] for t in (batch.get("trials") or [])[:1]]
            == [t["kage"] for t in (first.get("trials") or [])[:1]],
            "baseline drift",
        )
        a = mark(teacher, ori)
        b = mark(teacher, new)
        for j, name in enumerate(("shippori", "sans")):
            for z, mask in ((a, old[j]), (b, ink[0, j])):
                for k, v in scoring(refs[j][i], mask).items():
                    z[name + "." + k] = v
        before.append(a)
        after.append(b)
        first_parts = keys(ori[0]) if ori else None
        known = keys(teacher)
        choices = []
        lead = None
        for j, q in enumerate(new):
            if q:
                case = found["pairs"][j]
                trial = case["trial"]
                ready[str(j + 1)] += 1
                check(
                    abs(
                        scoring(refs[0][i], ink[j, 0])["iou128"]
                        - trial["fitted"]["iou"]
                    )
                    < 1e-7,
                    "not the fitted impression",
                )
                if keys(q) != first_parts:
                    choices.append(q)
                if keys(q) == known:
                    lead = j
        if lead is not None:
            rank[str(lead + 1)] += 1
        for name in ("first", "second", "all"):
            if a["both"]:
                continue
            if name == "all":
                show = choices
            else:
                show = choices[: 1 if name == "first" else 2]
            if any(keys(q) == known for q in show):
                watched[name] += 1
        mixed = bool(new[0] and len(set(found["pairs"][0]["entries"])) == 2)
        if not ori and b["both"]:
            watched["fromMissing"] += 1
        if mixed:
            watched["mixed"] += 1
        if mixed and b["both"] and not a["both"]:
            watched["mixedWin"] += 1
        if a["both"] != b["both"] or not ori or not b["both"]:
            examples.append(
                {
                    "scalar": int(u),
                    "old": ori[0] if ori else None,
                    "rank": new,
                    "was": a["both"],
                    "now": b["both"],
                    "foundAt": lead + 1 if lead is not None else 0,
                    "shared": not mixed,
                }
            )
        if a["available"] and b["available"]:
            only.append(i)
    rng = np.random.default_rng(18761)

    def fields(rows):
        return {k: np.array([v[k] for v in rows]) for k in rows[0]}

    first, last = fields(before), fields(after)
    result = contrast(first, last, rng)
    shared = contrast(
        {k: v[only] for k, v in first.items()},
        {k: v[only] for k, v in last.items()},
        rng,
    )
    gains = result["both"]["gains"]
    failures = result["both"]["losses"]
    stats = {
        "version": 1,
        "group": g,
        "total": total,
        "files": {
            p: hash_of(root / p)
            for p in (
                "pool.jsonl",
                "stable.jsonl",
                "batch.bin",
                "recovered.jsonl",
                "recovered.bin",
            )
        },
        "ranking": manifest,
        "printed": ready,
        "correctAt": rank,
        "union": watched,
        "all": result,
        "availableInBoth": len(only),
        "paired": shared,
        "twoSidedBinomial": binomtest(gains, gains + failures).pvalue
        if gains + failures
        else None,
        "seed": 18761,
    }
    (root / "recover-review.json").write_text(
        json.dumps(examples, ensure_ascii=False, allow_nan=False) + "\n"
    )
    (root / "recover.json").write_text(
        json.dumps(stats, indent=1, allow_nan=False) + "\n"
    )
    print(
        g,
        total,
        result["both"],
        result["exact"],
        dict(ready),
        dict(watched),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("suites", nargs="+", choices=("val", "test", "extra"))
    a = p.parse_args()
    for suite in a.suites:
        replay(a.folder, suite)

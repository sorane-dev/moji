"""Compare fixed and predicted endings on exactly the same approved roots.

This is a paired control on a set selected using the contextual arm. It
does not estimate the performance of either policy on unseen writing.
"""

import argparse
from collections import Counter, defaultdict

from sources import hash_of

from . import BASE, FACES, HOME, pack, read, require
from .route import FORMS, SUB
from .show import ENGINES, settings

CONTROL = HOME / "constant"


def plans():
    source = read(SUB / "reasons.json")
    chosen = source["chosen"]
    CONTROL.mkdir(exist_ok=True)
    manifests = {}
    for face in FACES:
        folder = BASE / "audit/next"
        suffix = "" if face == "Regular" else "-" + face.lower()
        base = folder / ("current" if not suffix else face.lower())
        active = folder / ("book-bar" + suffix)
        fixed = folder / ("book-bar-fixed" + suffix)
        specs = [read(p / "quality_drawing.json") for p in (base, active, fixed)]
        for field in (
            "glyph_count",
            "part_profile",
            "mincho_params",
            "gothic_params",
            "references",
        ):
            require(all(s[field] == specs[0][field] for s in specs), "input mismatch")
        x, y, z = [read(p / "quality_stamps.json") for p in (base, active, fixed)]
        require(x.keys() == y.keys() == z.keys(), "mixed runs")
        for key, a in x.items():
            require(a["input"] == y[key]["input"] == z[key]["input"], "changed input")
        for key in chosen:
            require(y[key]["changed"] and z[key]["changed"], "unpaired edit")
        options = specs[2]["optical"]
        require(
            options
            == {"weight": face, "response": "Balanced", "finish": "BookBarFixed"},
            "incorrect pen",
        )
        plan = read(SUB / (face + ".json"))
        require(
            plan["allow"] == {n: y[n]["proposal"] for n in chosen}, "wrong treatment"
        )
        target = CONTROL / (face + ".json")
        target.write_text(
            pack(
                {
                    "format": 1,
                    "optical": options,
                    "allow": {n: z[n]["proposal"] for n in chosen},
                }
            )
            + "\n"
        )
        manifests[face] = hash_of(target)
    (CONTROL / "reasons.json").write_text(
        pack(
            {
                "chosen": chosen,
                "plans": manifests,
                "source": hash_of(SUB / "reasons.json"),
            }
        )
        + "\n"
    )
    print(chosen, manifests)


def outcomes(first, second):
    """Only differences from the common reference are recorded. Matched
    events cancel. An absent event on either arm is the original state."""
    result = Counter()
    for sign, events in [(-1, first), (1, second)]:
        for level, kind, position, side in events:
            result[level, kind, position] += sign * (1 if side == "gained" else -1)
    require(all(abs(v) <= 1 for v in result.values()), "different initial conditions")
    return [[*k, "gained" if v > 0 else "lost"] for k, v in sorted(result.items()) if v]


def pairs():
    counts = defaultdict(Counter)
    for face in FACES:
        for fmt in FORMS:
            d = read(HOME / f"proofs/pairs-{face}-{fmt}.json")
            for mode, row in d["summary"].items():
                counts[mode].update(row)
    return dict(counts)


def methods(case, tag):
    arms = ("median", "joint")
    diameters = {}
    studies = defaultdict(Counter)
    for fmt in FORMS:
        x = read(HOME / f"proofs/{tag}-{fmt}-{case[1:3].upper()}.json")["details"][case]
        (m,) = x["measure"].values()
        diameters[fmt] = {k: round(v["diameter"], 4) for k, v in m.items()}
        for trial in x["audit"].values():
            for arm in arms:
                studies[arm]["total"] += 1
                studies[arm]["adds"] += int(trial[arm]["added"])
                studies[arm]["clears"] += any(
                    t["kind"] == "new_counters" for t in trial[arm]["resolved"]
                )
    return {"width": diameters, "audits": dict(studies)}


def report():
    constant = read(CONTROL / "reasons.json")
    require(constant["source"] == hash_of(SUB / "reasons.json"), "stale contrast")
    names = constant["chosen"]
    totals = defaultdict(lambda: defaultdict(Counter))
    joined = {}
    for face in FACES:
        for engine in ENGINES:
            stem = f"{face}-{engine}"
            chunks = []
            for bucket, policy in (("checks-constant", CONTROL), ("checks", SUB)):
                d = read(HOME / bucket / (stem + ".json"))
                pixels = HOME / bucket / (stem + "-pixels.json")
                require(
                    hash_of(pixels) == d["pixels"]
                    and hash_of(policy / (face + ".json")) == d["policy"],
                    "inconsistent figures",
                )
                chunks.append((d, read(pixels)))
            (x, a), (y, b) = chunks
            require(
                x["version"] == y["version"]
                and a.keys() == b.keys() == x["samples"].keys() == y["samples"].keys(),
                "different environment",
            )
            joined[stem] = {
                "version": x["version"],
                "hashes": [r["pixels"] for r, _ in chunks],
            }
            for key, frames in a.items():
                name, mode = key.split("/")
                require(name in names, "unexpected glyph")
                team = defaultdict(list)
                for size, (pa, pb, q, r) in enumerate(
                    zip(
                        frames,
                        b[key],
                        x["samples"][key],
                        y["samples"][key],
                        strict=True,
                    ),
                    9,
                ):
                    require(
                        pa[0] == pb[0] and q["size"] == r["size"] == size,
                        "control differs",
                    )
                    team["fixedVsOld"].append(q)
                    team["learnedVsOld"].append(r)
                    team["learnedVsFixed"].append(
                        {
                            "changed": pa[1] != pb[1],
                            "events": outcomes(q["events"], r["events"]),
                        }
                    )
                for label, rows in team.items():
                    result = settings({key: rows})
                    for group in ("all", name, engine, face, mode):
                        totals[label][group].update(result)
    per_name = {n: {w: methods(n, w) for w in FACES} for n in names}
    for label, v in totals.items():
        print(label, v["all"])
        require(v["all"]["pairs"] == len(names) * 3 * 17 * 10, "missing settings")
    result = {
        "names": names,
        "outline": per_name,
        "paired": totals,
        "candidatesBeforeFilter": pairs(),
        "inputs": joined,
    }
    (CONTROL / "comparison.json").write_text(pack(result) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("plans", "proofs"))
    action = p.parse_args().action
    if action == "plans":
        plans()
    else:
        report()

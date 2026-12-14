"""Find independently supported separations after a frozen T-junction repair."""

import csv
import json
import sys
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np
from junction_report import decision, read_csv
from score_junctions import score_one, separation_problem, spacing_controls


def prepare(prior, out):
    if prior.resolve() == out.resolve():
        raise ValueError("use a separate output directory")
    cases = json.loads((prior / "cases.json").read_bytes())
    rows = read_csv(prior / "site/review.csv")
    batch = []
    for i, (case, row) in enumerate(zip(cases, rows, strict=True)):
        if case["index"] != int(row["index"]) or case["ref_diff"] != row["ref"]:
            raise ValueError("previous selection mismatch")
        if row["decision"] == "island":
            batch.append(dict(case, prior=i))
    out.mkdir(parents=True, exist_ok=True)
    (out / "cases.json").write_text(json.dumps(batch, separators=(",", ":")))
    print(len(batch), "junctions with extra touching strokes")


def select(job):
    out, ordinal, case, old = job
    i = case["prior"]
    prior = out / "trial" / f"{ordinal // 128:03}.bin"
    a, b = np.memmap(
        prior, mode="r", dtype="u1", offset=ordinal % 128 * 131072, shape=(2, 256, 256)
    )
    plate = cv2.imread(str(Path(case["tile"])), 0)
    ref, standard, original, joined, noto = (
        (255 - plate).reshape(8, 256, 5, 256).transpose(0, 2, 1, 3)[i % 8]
    )
    base = out / "trial/spacing" / str(case["index"])
    data = json.loads(base.with_suffix(".json").read_bytes())
    if (
        data["index"] != case["index"]
        or data["kage"] != case["kage"]
        or not np.array_equal(a, original)
        or not np.array_equal(b, joined)
    ):
        raise ValueError("junction replay mismatch")
    info = {
        "index": case["index"],
        "ref": case["ref_diff"],
        "contacts": data["contacts"],
        "trials": len(data["proposals"]),
    }
    if not data["proposals"]:
        return info | {"reason": "no_fit" if data["contacts"] else "no_contact"}, None
    draws = np.memmap(base.with_suffix(".bin"), mode="r", dtype="u1").reshape(
        -1, 256, 256
    )
    if len(draws) != len(data["proposals"]):
        raise ValueError("truncated candidate batch")
    controls = spacing_controls(ref, joined)
    reasons = Counter()
    for k, proposal in sorted(
        enumerate(data["proposals"]), key=lambda t: -t[1]["score"]
    ):
        candidate = draws[k]
        reason = separation_problem(ref, joined, candidate, proposal, controls)
        if reason:
            reasons[reason] += 1
            continue
        meta = {"edits": case["edits"], "spacing": proposal}
        score = score_one(
            case, meta, ref, standard, noto, original, candidate, joined=joined
        )
        reason = decision(old, score)
        if reason != "pass":
            reasons[reason] += 1
            continue
        if abs(score["proposal_ipa"] - proposal["score"]) > 1e-10:
            raise ValueError("primary IoU mismatch")
        return info | {"reason": "pass"}, (k, score)
    return info | {"reason": reasons.most_common(1)[0][0]}, None


def apply(root, prior, out):
    rows = read_csv(root / "site/comparison.csv")
    batch = json.loads((out / "cases.json").read_bytes())
    cases = json.loads((prior / "cases.json").read_bytes())
    scores = read_csv(prior / "proposals.csv")
    selected = out / "selected"
    (selected / "render").mkdir(parents=True, exist_ok=True)
    (selected / "joined").mkdir(exist_ok=True)
    jobs = []
    for ordinal, case in enumerate(batch):
        i = case["prior"]
        row = rows[case["index"]]
        if case["index"] != cases[i]["index"] or decision(row, scores[i]) != "island":
            raise ValueError("not a pending spacing case")
        if ordinal % 128 == 0:
            meta = json.loads(
                (out / "trial" / f"{ordinal // 128:03}.json").read_bytes()
            )
        item = meta[ordinal % 128]
        if item["index"] != case["index"] or item["kage"] != case["kage"]:
            raise ValueError("unexpected trial order")
        case.update(tile=str(prior / f"site/tiles/{i // 8}.png"), edits=item["edits"])
        jobs.append((out, ordinal, case, row))
    with get_context("spawn").Pool(
        5, initializer=cv2.setNumThreads, initargs=(1,)
    ) as pool:
        results = pool.map(select, jobs)
    with (out / "audit.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=results[0][0].keys())
        w.writeheader()
        w.writerows(info for info, _ in results)
    wins = {}
    for c, (info, result) in zip(batch, results, strict=True):
        cases[c["prior"]]["spacing_status"] = info["reason"]
        if result is not None:
            wins[c["prior"]] = result
    for start in range(0, len(cases), 128):
        stem = f"{start // 128:03}"
        source = prior / "render" / stem
        target = selected / "render" / stem
        meta = json.loads(source.with_suffix(".json").read_bytes())
        draws = np.fromfile(source.with_suffix(".bin"), dtype="u1").reshape(
            -1, 2, 256, 256
        )
        for i in range(start, start + len(meta)):
            if i not in wins:
                continue
            k, scores[i] = wins[i]
            base = out / "trial/spacing" / str(cases[i]["index"])
            option = json.loads(base.with_suffix(".json").read_bytes())["proposals"][k]
            svg = option.pop("svg")
            cases[i]["spacing"] = option
            meta[i - start].update(svg=svg, spacing=option)
            draws[i - start, 1].tofile(selected / "joined" / f"{cases[i]['index']}.bin")
            draws[i - start, 1] = np.memmap(
                base.with_suffix(".bin"),
                mode="r",
                dtype="u1",
                offset=k * 65536,
                shape=(256, 256),
            )
        draws.tofile(target.with_suffix(".bin"))
        target.with_suffix(".json").write_text(json.dumps(meta, separators=(",", ":")))
    (selected / "cases.json").write_text(json.dumps(cases, separators=(",", ":")))
    with (selected / "proposals.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=scores[0].keys())
        w.writeheader()
        w.writerows(scores)
    print(Counter(r["reason"] for r, _ in results))


if __name__ == "__main__":
    {"prepare": prepare, "apply": apply}[sys.argv[1]](*map(Path, sys.argv[2:]))

"""Evaluate per-instance stroke edits on residual joins after the usage experiment."""

import argparse
import csv
import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from build_part_usage import ROOT, digest
from crown_refine import read_cases
from crown_report import clean, hit, holds
from crown_usage import ink_crossings


def fonts(folder):
    sources = {
        s["id"]: s
        for s in json.loads((ROOT / "data/sources.json").read_text())["sources"]
    }
    for key in ("ipamj-reference-font", "gj-reference-font"):
        (artifact,) = sources[key]["artifacts"]
        path = folder / key / artifact["name"]
        if digest(path) != artifact["sha256"]:
            raise ValueError(f"Wrong reference font: {key}")
        yield path


def inputs(args):
    meta = json.loads((args.baseline / "run.json").read_text())
    path = args.data / "index.tsv"
    if (
        digest(path) != meta["index_sha256"]
        or meta["preset"] != "mincho-v5"
        or not meta["refined"]
    ):
        raise ValueError("Use the same mincho-v5 index and refined baseline")
    with path.open() as f:
        index = list(csv.DictReader(f, delimiter="\t"))
    changed = {r["id"]: r for r in read_cases(args.usage / "changes.jsonl")}
    for r in read_cases(args.baseline / "cases.jsonl"):
        if r["group"] not in ("grass", "split", "gj") or not r.get("fit"):
            continue
        if r["id"] in changed:
            new = changed.pop(r["id"])
            if (
                new["fit"]["before"] != r["fit"]["quality"]
                or new["slot"] != r["slot"]
                or new["choices"] != r["choices"]
            ):
                raise ValueError("dictionary result and baseline differ")
            r = new
        if not r["fit"]["quality"]["connectivity"]["joins"]:
            continue
        face = index[r["slot"]]
        if r["id"] != face["kage"] or r["cp"] != face["cp"]:
            raise ValueError("Fit-Gap row mismatch")
        job = {
            "id": r["id"],
            "gid": int(face["gid"]),
            "src": int(face["src"]),
            "kage": r["fit"]["kage"],
            "deps": r["deps"],
        }
        yield r, job
    if changed:
        raise ValueError("unexpected dictionary results")


def draw(args, jobs, *, oracle=False, paired=False):
    if oracle and paired:
        raise ValueError("pair search must not use oracle inputs")
    with (
        tempfile.TemporaryFile(mode="w+") as data,
        tempfile.TemporaryFile(mode="w+") as output,
    ):
        for job in jobs:
            print(json.dumps(job, separators=(",", ":")), file=data)
        data.seek(0)
        subprocess.run(
            [
                args.fitter.resolve(),
                "--pair" if paired else "--oracle" if oracle else "--strokes",
                *fonts(args.fonts),
            ],
            stdin=data,
            stdout=output,
            check=True,
        )
        output.seek(0)
        results = [json.loads(x) for x in output]
    if [r["id"] for r in results] != [j["id"] for j in jobs]:
        raise ValueError("incomplete or reordered stroke results")
    return results


def stable(row, trial):
    before = row["fit"]
    if (
        row["id"] != trial["id"]
        or trial["original"] != before["image"]
        or trial["reference"] != before["reference"]
        or trial["before"] != before["quality"]
    ):
        raise ValueError(f"Cannot reproduce input for {row['id']}")
    fit = trial.get("fit")
    if not fit:
        return False
    source = ink_crossings(trial["reference"])
    old = float(abs(ink_crossings(trial["original"]) - source).mean())
    if "first_image" in row:
        old = min(old, float(abs(ink_crossings(row["first_image"]) - source).mean()))
    new = float(abs(ink_crossings(fit["image"]) - source).mean())
    if new > old + 0.05:
        trial["status"] = "crossings"
        return False
    return True


def metadata(row, t):
    fit = t.get("fit") if t["status"] == "improved" else None
    q = t["before"]
    m = {
        "id": row["id"],
        "group": row["group"],
        "cp": row["cp"],
        "guess": row["choices"][0]["char"],
        "target": row["target"],
        "hit": hit(row, 1) if row["target"] else None,
        "status": t["status"],
        "contacts": len(t["contacts"]),
        "tried": t.get("tried", 0),
        "joins": q["connectivity"]["joins"],
        "iou": q["iou"],
    }
    if fit:
        c = t["contacts"][fit["contact"]]
        i, j = c["strokes"]
        a, b = t["paths"][i][0], t["paths"][j][0]
        q = fit["quality"]
        m.update(
            source="inside" if a == b else "crown" if 0 in (a, b) else "adjacent",
            mode=fit["mode"],
            stroke=fit["stroke"] + 1,
            other=(j if fit["stroke"] == i else i) + 1,
            x=round(c["x"], 1),
            y=round(c["y"], 1),
            before256=fit["iou256"][0],
            after256=fit["iou256"][1],
            after_joins=q["connectivity"]["joins"],
            after_iou=q["iou"],
            clean=clean(q),
            hold="、".join(holds({**row, "fit": fit})),
        )
    return m


def summary(records):
    def count(group):
        improved = [r for r in group if r["status"] == "improved"]
        kept = [r for r in improved if not r["hold"]]
        return {
            "total": len(group),
            "contact": sum(r["contacts"] > 0 for r in group),
            "tried": sum(r["tried"] for r in group),
            "improved": len(improved),
            "joins_removed": sum(r["joins"] - r["after_joins"] for r in improved),
            "resolved": sum(r["after_joins"] == 0 for r in improved),
            "clean": sum(r["clean"] for r in improved),
            "kept": len(kept),
            "known_kept": sum(r["hit"] is not None for r in kept),
            "mismatch": sum(r["hit"] is False for r in improved)
            if any(r["hit"] is not None for r in improved)
            else None,
            "wrong_kept": sum(r["hit"] is False for r in kept)
            if any(r["hit"] is not None for r in kept)
            else None,
        }

    changed = [r for r in records if r["status"] == "improved"]
    known = [r for r in changed if r["hit"] is not None]

    def average(k):
        return sum(r[k] for r in changed) / len(changed) if changed else None

    return {
        "all": count(records),
        **{
            g: count([r for r in records if r["group"] == g])
            for g in ("grass", "split", "gj")
        },
        "screen": Counter(r["status"] for r in records),
        "modes": Counter(r["mode"] for r in changed),
        "location": Counter(r["source"] for r in changed),
        "known_bases": len({r["cp"].split("_")[0] for r in known}),
        "known_kept_bases": len(
            {r["cp"].split("_")[0] for r in known if not r["hold"]}
        ),
        "mean_iou128": [average("iou"), average("after_iou")],
        "mean_iou256": [average("before256"), average("after256")],
    }


def evaluate(args, rows, jobs, results):
    if len(rows) != len(jobs) or len(jobs) != len(results):
        raise ValueError("missing input or trial")
    changes = []
    replay = []
    records = []
    for row, job, t in zip(rows, jobs, results):
        if stable(row, t):
            f = t["fit"]
            if f["extra"].keys() & row["deps"].keys():
                raise ValueError("a private dependency shadows an existing name")
            deps = {**row["deps"], **f["extra"]}
            proposal = {
                **row,
                "deps": deps,
                "fit": {**f, "before": t["before"], "reference": t["reference"]},
                "prior_kage": row["fit"]["kage"],
                "contact": t["contacts"][f["contact"]],
            }
            proposal["holds"] = holds(proposal)
            changes.append(proposal)
            replay.append({**job, "kage": f["kage"], "deps": deps, "replay": True})
        records.append(metadata(row, t))
    # Reparse all definitions in a fresh process, independently of the optimizer.
    for row, t in zip(changes, draw(args, replay)):
        fit = row["fit"]
        if (
            fit["quality"] != t["before"]
            or fit["image"] != t["original"]
            or fit["image256"] != t["image256"]
        ):
            raise ValueError(f"Replay failure for {row['id']}")
    total = summary(records)
    total["round"] = 2 if "locked" in jobs[0] else 1
    total["followup"] = (
        total["round"] == 1
        and args.second
        and total["all"]["improved"] > total["all"]["resolved"]
    )
    total["replayed"] = len(changes)
    print(json.dumps(total), flush=True)
    with (args.out / "changes.jsonl").open("w") as f:
        for row in changes:
            print(json.dumps(row, ensure_ascii=False), file=f)
    (args.out / "summary.json").write_text(json.dumps(total, indent=2) + "\n")
    with (args.out / "audit.tsv").open("w", newline="") as f:
        keys = dict.fromkeys(k for m in records for k in m)
        writer = csv.DictWriter(f, fieldnames=list(keys), delimiter="\t")
        writer.writeheader()
        writer.writerows(records)
    report(args.out, total, records, results, jobs)
    return changes


def report(out, total, records, results, jobs):
    examples = {"jmj-022278": 0, "jmj-021708": 1, "jmj-022072": 2}
    cards = []
    for m, t, job in zip(records, results, jobs):
        if m["status"] != "improved":
            continue
        f = t["fit"]
        cards.append(
            {
                **m,
                "image": f["image"],
                "prior": t["original"],
                "reference": t["reference"],
                "kage": f["kage"],
                "defs": {
                    k: v
                    for k, v in {**job["deps"], **f["extra"]}.items()
                    if k.startswith("local-stroke-")
                },
            }
        )
    cards.sort(
        key=lambda m: (
            examples.get(m["id"], 3),
            bool(m["hold"]),
            m["hit"] is not False,
            m["group"] != "gj",
            m["id"],
        )
    )
    data = json.dumps(
        {"summary": total, "cards": cards}, ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    template = Path(__file__).with_name("crown_strokes.html").read_text()
    (out / "index.html").write_text(template.replace("{{results}}", data))


def run_round(args, rows, jobs):
    args.out.mkdir(parents=True, exist_ok=True)
    results = draw(args, jobs)
    changes = evaluate(args, rows, jobs, results)
    with (args.out / "scan.jsonl").open("w") as f:
        for t in results:
            print(json.dumps(t), file=f)
    return changes


def second_inputs(rows, jobs, changes):
    remaining = {
        r["id"]: r for r in changes if r["fit"]["quality"]["connectivity"]["joins"]
    }
    for row, job in zip(rows, jobs):
        if row["id"] in remaining:
            updated = remaining[row["id"]]
            fit = updated["fit"]
            yield (
                {**updated, "first_image": row["fit"]["image"]},
                {
                    **job,
                    "kage": fit["kage"],
                    "deps": updated["deps"],
                    "locked": fit["stroke"],
                },
            )


def combined(first, second):
    # A second edit updates an existing draft. Count the glyph once.
    latest = {r["id"]: r for r in first}
    for r in second:
        old = latest[r["id"]]["fit"]
        if (
            r["fit"]["before"] != old["quality"]
            or r["fit"]["stroke"] == old["stroke"]
            or r["fit"]["quality"]["connectivity"]["joins"]
            >= old["quality"]["connectivity"]["joins"]
        ):
            raise ValueError(f"Invalid second adjustment for {r['id']}")
        latest[r["id"]] = r
    kept = [r for r in latest.values() if not r["holds"]]
    known = [r for r in kept if r["target"]]
    return {
        "improved": len(latest),
        "resolved": sum(
            not r["fit"]["quality"]["connectivity"]["joins"] for r in latest.values()
        ),
        "clean": sum(clean(r["fit"]["quality"]) for r in latest.values()),
        "kept": len(kept),
        "known_kept": len(known),
        "known_kept_bases": len({r["cp"].split("_")[0] for r in known}),
        "wrong_known": [r["id"] for r in known if not hit(r, 1)],
        "gj_kept": sum(r["group"] == "gj" for r in kept),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("baseline", "usage", "out", "fonts"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--data", type=Path, default=Path("site/public/fit-gap/data"))
    parser.add_argument(
        "--second",
        action="store_true",
        help="try another stroke when the first edit leaves a join",
    )
    parser.add_argument(
        "--fitter", type=Path, default=Path("target/release/examples/crown_fit")
    )
    args = parser.parse_args()
    if any(
        d.resolve() in (args.baseline.resolve(), args.usage.resolve())
        for d in (args.out, args.out / "second")
    ):
        parser.error("a new output directory is required")
    pairs = list(inputs(args))
    if not pairs:
        parser.error("no residual joins")
    rows, jobs = zip(*pairs)
    changes = run_round(args, rows, jobs)
    if args.second and (next_pairs := list(second_inputs(rows, jobs, changes))):
        second = argparse.Namespace(**{**vars(args), "out": args.out / "second"})
        updates = run_round(second, *zip(*next_pairs))
        overall = combined(changes, updates)
        (args.out / "combined.json").write_text(json.dumps(overall, indent=2) + "\n")
        print(json.dumps(overall))


if __name__ == "__main__":
    main()

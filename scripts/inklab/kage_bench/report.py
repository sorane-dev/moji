"""Aggregate counts from glyph-level evidence. Do not publish source images."""

from collections import defaultdict
from argparse import ArgumentParser
from pathlib import Path
import csv
import json
import numpy as np
from sources import hash_of
from .probe import PIN, OLD, LAB, DEFAULT, CATALOG
from .signals import ROOT, flags, single, lines, PROFILES
from .readback import SCRIPTS, SUFFIXES, pair


def movement(before, after):
    assert len(before) == len(after)
    before = np.asarray(before)
    after = np.asarray(after)
    return dict(
        before=int((before > 0).sum()),
        after=int((after > 0).sum()),
        improved=int((after < before).sum()),
        worse=int((after > before).sum()),
        resolved=int(((before > 0) & (after == 0)).sum()),
        new=int(((after > 0) & (before == 0)).sum()),
    )


def quality(repo):
    docs = lines(ROOT / "audit.jsonl")
    subset = [d for d in docs if d["was"]]
    cases = {}
    contrasts = {}
    provenance = {k: single(LAB / k / "quality_summary.json") for k in PROFILES[:3]}
    for j, label in enumerate(PROFILES):

        def get(d, origin, mode="review"):
            return d[origin]["profiles"][j][mode]

        a, b = ([flags(get(d, loc)) for d in subset] for loc in ["was", "current"])
        historical = movement(a, b)
        historical["improvedWithLessOverlap"] = sum(
            t < u and get(r, "current")["iou"] < get(r, "was")["iou"]
            for r, u, t in zip(subset, a, b, strict=True)
        )
        review = np.array([flags(get(r, "current")) for r in docs])
        outline = np.array([flags(get(r, "current", "outline")) for r in docs])
        if j < 3:
            now = provenance[label]
            assert (review > 0).sum() == now["ai_gj_cross_style"]["mincho_topo_error_glyphs"]
        short = SCRIPTS[label]
        output = {}
        ivs = {}
        for tag in SUFFIXES:
            prefix = ROOT / f"{tag}-{short}"
            rows = lines(prefix.with_suffix(".jsonl"))
            assert [r["name"] for r in rows] == [r["name"] for r in docs]
            output[tag] = movement(review, [flags(r) for r in rows])
            with prefix.with_suffix(".tsv").open() as f:
                ivs_cases = list(csv.DictReader(f, delimiter="\t"))
            assert len(ivs_cases) == provenance["regular"]["ivs_summary"]["pair_count"]
            ivs[tag] = sum(r["collapsed"] == "true" for r in ivs_cases)
        cases[label] = dict(
            history=historical, outline=movement(review, outline), fonts=output, ivs=ivs
        )
        contrasts[label] = review
    r = provenance["regular"]
    return dict(
        current=single(repo / CATALOG)["generated_phase"],
        previous=single(LAB / "previous.json")["generated_phase"],
        total=r["total_queued"],
        evaluated=r["total_evaluated"],
        empty=r["ref_empty_count"],
        ivsPairs=r["ivs_summary"]["pair_count"],
        ivsBases=r["ivs_summary"]["base_codepoints_evaluated"],
        ai=len(docs),
        modified=len(subset),
        profiles=cases,
        onlyOtherWeight=int(
            (
                (np.maximum(contrasts["light"], contrasts["medium"]) > 0)
                & (contrasts["regular"] == 0)
            ).sum()
        ),
        increasedOnAnotherWeight=int(
            (np.maximum(contrasts["light"], contrasts["medium"]) > contrasts["regular"]).sum()
        ),
    )


def export():
    data = {}
    methods = {"ttf": "ttf", "otf": "cff", "fine.otf": "fine"}
    for label in PROFILES:
        for group in ["MJ", "GJ"]:
            item = single(LAB / f"controls-{label}-{group}.json")
            values = defaultdict(list)
            name = pair(label, group, "ttf").with_suffix(".parity.tsv").name
            with (LAB / "inspect" / label / name).open() as f:
                for row in csv.DictReader(f, delimiter="\t"):
                    mode = methods[row["mode"]]
                    v = [float(row[key]) for key in ("binary", "soft", "mae")]
                    values[mode, row["side"]].append(v)
            for (m, side), rows in values.items():
                v = np.array(rows)
                item["files"][m].setdefault("parity", {})[side] = dict(
                    n=len(v),
                    mean={k: x for k, x in zip(["binary", "soft", "mae"], v.mean(0), strict=True)},
                )
            data.setdefault(label, {})[group] = item
    return data


def hint():
    results = {}
    for label in ("regular", "gothic"):
        root = LAB / "hints" / label
        screen = single(root / "screen.json")
        ivs = single(root / "ivs.json")
        tables = single(root / "tables.json")
        assert screen["methods"] == ivs["labels"] == ["off", *list(tables)]
        items = {
            k: v["mean"] if isinstance(v, dict) else v for k, v in screen["total"]["items"].items()
        }
        device = {}
        for platform in ("browser", "os"):
            rec = single(root / (platform + ".json"))
            device[platform] = {
                k: {a: q for a, q in r.items() if a != "grid"} if isinstance(r, dict) else r
                for k, r in rec.items()
            }
        results[label] = dict(
            methods=screen["methods"],
            tables=tables,
            metrics=items,
            n=screen["total"]["n"],
            glyphs=screen["glyphs"],
            ivs=ivs,
            devices=device,
        )
    return results


def compile_report(repo):
    meta = single(LAB / "inputs.json")
    assert meta["engine"] == PIN and meta["previous"] == OLD
    parts = single(LAB / "profiles/summary.json")
    rolls = parts.pop("parents")
    clipped = single(LAB / "profiles/context.json")
    parts["context"] = clipped
    assert len(rolls) == parts["regular"]["targets"]
    results = dict(
        pin=PIN,
        previous=OLD,
        provenance=meta,
        cohort=quality(repo),
        parts=parts,
        export=export(),
        hints=hint(),
    )
    return results, rolls


def write(file, data):
    s = json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    assert not any(p in s for p in ("/home/", "file:///", "data:image", "ref_png"))
    file.write_text(s)
    print(file, len(s), hash_of(file))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--out", type=Path, default=LAB)
    args = p.parse_args()
    report, parents = compile_report(args.repo)
    args.out.mkdir(exist_ok=True, parents=True)
    write(args.out / "kage-checks.json", report)
    write(args.out / "kage-parents.json", dict(pin=PIN, parents=parents))

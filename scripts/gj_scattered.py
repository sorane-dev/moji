"""Measure ordered, non-contiguous KAGE component retrieval without a font."""

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import gj_reuse as reuse
from build_part_usage import ROOT, digest
from crown_missing import save
from crown_residual import write
from gj_boundary import usage_cases
from gj_reuse import family

BOWL, MOUNTAIN, EXIT = "u51f5", "u5c71", "u51fa"
OPEN = {BOWL, MOUNTAIN, EXIT}


def gaps(hit):
    indices = hit["indices"]
    return indices[-1] - indices[0] + 1 - len(indices)


def interleave(root, first, count):
    """Move a real adjacent entry inside the hidden group. Keep its coordinates,
    all unrelated entries in order and the exact set of strokes. Don't move markers."""
    fields = root.split("$")
    end = first + count
    if end < len(fields) and not fields[end].startswith("0:"):
        neighbor = fields.pop(end)
    elif first and not fields[first - 1].startswith("0:"):
        neighbor = fields.pop(first - 1)
        first -= 1
    else:
        return None
    fields.insert(first + 1, neighbor)
    return "$".join(fields), [first, *range(first + 2, first + count + 1)]


def probes(rows, locations):
    for r in rows:
        for c in r["controls"]:
            i = c["position"]
            if locations is not None:
                if (r["id"], i) not in locations:
                    continue
                if locations[r["id"], i] != c["expected"]:
                    raise ValueError("usage index does not match glyph")
            for mode in ("flat", "jitter"):
                root = c[mode + "_root"]
                tests = [
                    (mode, (root, list(range(i, i + c["count"])))),
                    (mode + "_gap", interleave(root, i, c["count"])),
                ]
                for label, test in tests:
                    if test is None:
                        continue
                    kage, expected = test
                    yield (
                        {
                            "id": r["id"],
                            "mode": label,
                            "position": i,
                            "expected": c["expected"],
                            "indices": expected,
                        },
                        kage,
                    )


def maximal(hits):
    # Geometry arrives in increasing RMS order. A smaller subset of the same
    # strokes should not win solely because it is easier to fit.
    larger = [set(h["indices"]) for h in hits]
    return [h for h, s in zip(hits, larger) if not any(s < t for t in larger)]


def pick(hits):
    options = maximal(hits)
    if not options:
        return None
    best = options[0]
    if any(
        (h["indices"] != best["indices"] or family(h["name"]) != family(best["name"]))
        and h["rms"] <= best["rms"] + 0.5
        for h in options[1:]
    ):
        return None
    return best


def check(probe, hits):
    def same(h):
        return probe["indices"] == h["indices"] and family(probe["expected"]) == family(
            h["name"]
        )

    result = {**probe, "indices": ",".join(map(str, probe["indices"]))}
    for label, items in (
        ("run", [h for h in hits if not gaps(h)]),
        ("skip", hits),
        ("near", [h for h in hits if h["rms"] <= hits[0]["rms"] + 0.5]),
    ):
        result[label + "_found"] = any(same(h) for h in items)
        chosen = pick(items)
        result[label] = (
            "held" if chosen is None else "match" if same(chosen) else "wrong"
        )
        if chosen:
            result[label + "_name"] = chosen["name"]
            result[label + "_indices"] = ",".join(map(str, chosen["indices"]))
    return result


def controls(args, jobs, locations=None):
    rows = reuse.run(args, "blind", jobs)
    cases = list(probes(rows, locations))
    inputs = [{"id": str(n), "gid": 0, "kage": raw} for n, (_, raw) in enumerate(cases)]
    found = reuse.run(args, "locate", inputs)
    results = [check(probe, r["geometry"]) for (probe, _), r in zip(cases, found)]
    write(args.out / "controls.tsv", results)
    summary = {}
    for mode in sorted({r["mode"] for r in results}):
        group = [r for r in results if r["mode"] == mode]
        summary[mode] = {"n": len(group)}
        for label in ("run", "skip", "near"):
            summary[mode][label] = dict(Counter(r[label] for r in group))
            summary[mode][label]["found"] = sum(r[label + "_found"] for r in group)
    return summary


def catalog(args, jobs):
    rows = reuse.run(args, "locate", jobs)
    save(args.out / "locations.jsonl", rows)
    extra = [(r["id"], h) for r in rows for h in r["geometry"] if gaps(h)]
    return {
        "n": len(rows),
        "contiguous": sum(len(r["geometry"]) for r in rows) - len(extra),
        "extra": len(extra),
        "affected": len({n for n, _ in extra}),
        "gaps": dict(Counter(gaps(h) for _, h in extra)),
        "families": dict(Counter(family(h["name"]) for _, h in extra)),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--catalog",
        type=Path,
        default=ROOT / "crates/moji-kage-editor/public/gj-catalog.json",
    )
    p.add_argument("--bin", type=Path, default=ROOT / "target/release/examples")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--dictionary", type=Path)
    p.add_argument("--db", type=Path)
    args = p.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        p.error("choose an empty output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    doc = json.loads(args.catalog.read_text())
    extra = json.loads(args.dictionary.read_text()) if args.dictionary else []
    lib, _, _ = reuse.library(doc, extra)
    (args.out / "library.json").write_text(json.dumps(lib))
    jobs = [
        {"id": item["glyphwiki_name"], "gid": 0, "kage": item["kage"]}
        for item in doc["items"]
        if not reuse.locked(item)
    ]
    summary = {
        "catalog": digest(args.catalog),
        "binary": digest(args.bin / "gj_reuse"),
        "dictionary": digest(args.dictionary) if args.dictionary else None,
        "templates": len(lib["names"]),
        "search": catalog(args, jobs),
        "gj": controls(args, jobs),
    }
    if args.db:
        gw = SimpleNamespace(bin=args.bin, out=args.out / "glyphwiki")
        gw.out.mkdir()
        db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            units, parents, positions, dump = usage_cases(db, lib["names"], OPEN)
        finally:
            db.close()
        (gw.out / "library.json").write_text(json.dumps(units))
        summary["glyphwiki"] = {
            "dump": dump,
            "templates": len(units["names"]),
            "placements": len(positions),
            **controls(gw, parents, positions),
        }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

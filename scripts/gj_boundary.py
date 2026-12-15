"""Test whether neighboring strokes disambiguate otherwise identical KAGE parts."""

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import gj_reuse as reuse
from build_part_usage import ROOT, digest
from crown_missing import save
from crown_residual import write
from crown_search import part
from gj_reuse import family

MOUTH, FRAME = "u53e3", "u56d7"
BOXES = {MOUTH, FRAME}
DAY, WHITE = "u65e5", "u767d"
STYLES = ("mincho", "gothic")
MODES = ("flat", "jitter")


def usage_cases(db, names):
    """Use only unqualified encoded parents with a direct reference. Keep
    GlyphWiki's definitions separate from the GJ catalog, even for homonyms."""
    (dump,) = db.execute(
        "SELECT value FROM metadata WHERE key='dump_sha256'"
    ).fetchone()
    locations = {}
    for code in sorted(BOXES | {DAY, WHITE}):
        for n, i, child in db.execute(
            "SELECT parent,ordinal,part FROM placement WHERE part GLOB ?", (code + "*",)
        ):
            if re.fullmatch(r"u[0-9a-f]{4,5}", n) and family(child) == code:
                locations[n, i] = child

    deps = {}

    def fetch(n, path=()):
        if n in path or len(path) >= 16:
            raise ValueError("invalid dependency " + n)
        if n in deps:
            return deps[n]
        (raw,) = db.execute("SELECT raw FROM glyph WHERE name=?", (n,)).fetchone()
        for entry in raw.split("$"):
            if ref := part(entry):
                fetch(ref, path + (n,))
        deps[n] = raw
        return raw

    patterns = [n for n in names if family(n) in BOXES | {DAY, WHITE}]
    for n in patterns:
        fetch(n)
    jobs = [
        {"id": n, "gid": 0, "kage": fetch(n)} for n in sorted({n for n, _ in locations})
    ]
    return {"names": patterns, "deps": deps}, jobs, locations, dump


def near(hits):
    return {family(t["name"]) for t in hits if t["rms"] <= hits[0]["rms"] + 0.5}


def inspect_hidden(args, rows):
    jobs, keys = [], []
    for r in rows:
        for c in r["controls"]:
            for mode in MODES:
                hits = c[mode]
                if not hits:
                    continue
                i, count = c["position"], c["count"]
                forms = near(hits)
                nested = {family(t["name"]) for t in c[mode + "_nested"]}
                if forms == {DAY} and WHITE in nested and count == 5 and i:
                    i -= 1
                    count += 1
                elif not (
                    forms <= BOXES
                    or (forms == {WHITE} and DAY in nested and count == 6)
                ):
                    continue
                jobs.append(
                    {
                        "id": r["id"],
                        "kage": c[mode + "_root"],
                        "gid": 0,
                        "region": [i, count],
                    }
                )
                keys.append((r["id"], c["position"], mode))
    return dict(zip(keys, reuse.run(args, "boundary", jobs)))


def box(context):
    """Resolve a box only with positive, unanimous evidence in both styles."""
    views = [context[k] for k in STYLES]
    if not all(v["strokes"] == 4 and len(v["areas"]) == 1 for v in views):
        return "open"
    if not any(v["neighbors"] for v in views):
        return MOUTH
    if any(out for v in views for _, _, out in v["neighbors"]):
        return "crossing"
    if not all(v["neighbors"] for v in views):
        return "mixed"
    if any(on for v in views for _, on, _ in v["neighbors"]):
        return "touching"
    return FRAME


def leading(context):
    if not all(context[k]["strokes"] == 6 and context[k]["lead_inner"] for k in STYLES):
        return "detached"
    if any(context[k]["lead_outer"] for k in STYLES):
        return "shared"
    return "attached"


def assess(args, jobs, locations=None):
    rows = reuse.run(args, "blind", jobs)
    if locations is not None:
        for r in rows:
            r["controls"] = [
                c for c in r["controls"] if (r["id"], c["position"]) in locations
            ]
            for c in r["controls"]:
                if c["expected"] != locations[r["id"], c["position"]]:
                    raise ValueError("usage index does not match glyph")
    contexts = inspect_hidden(args, rows)
    records = reuse.controls(rows)
    by_key = {(r["id"], c["position"]): c for r in rows for c in r["controls"]}
    save(
        args.out / "evidence.jsonl",
        [
            {"id": n, "position": i, "mode": m, **ctx}
            for (n, i, m), ctx in contexts.items()
        ],
    )
    for r in records:
        key = r["id"], r["position"]
        for mode in MODES:
            r[mode + "_context"] = r[mode]
            ctx = contexts.get((*key, mode))
            if not ctx:
                continue
            hits = by_key[key][mode]
            forms = near(hits)
            if forms <= BOXES:
                decision = box(ctx)
                if forms == BOXES and decision in BOXES:
                    r[mode + "_pick"] = next(
                        h["name"] for h in hits if family(h["name"]) == decision
                    )
                    r[mode + "_context"] = (
                        "match" if decision == family(r["expected"]) else "wrong"
                    )
            else:
                # A competing segmentation is outside the exact-span benchmark.
                # Log the contact, but don't count it as a recovered boundary.
                decision = leading(ctx)
            r[mode + "_evidence"] = decision

    write(args.out / "controls.tsv", records)
    stats = {"jobs": len(jobs), "spans": len(records)}
    for mode in MODES:
        stats[mode] = {
            suffix: dict(Counter(r[mode + column] for r in records))
            for suffix, column in (
                ("first", "_raw"),
                ("hold", ""),
                ("context", "_context"),
            )
        }
        stats[mode]["evidence"] = dict(
            Counter(r[mode + "_evidence"] for r in records if mode + "_evidence" in r)
        )
    return records, stats


def cli():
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
    return args


def main():
    args = cli()
    doc = json.loads(args.catalog.read_text())
    extra = json.loads(args.dictionary.read_text()) if args.dictionary else []
    lib, _, _ = reuse.library(doc, extra)
    (args.out / "library.json").write_text(json.dumps(lib))
    jobs = [
        {"id": item["glyphwiki_name"], "gid": 0, "kage": item["kage"]}
        for item in doc["items"]
        if not reuse.locked(item)
    ]
    _, gj = assess(args, jobs)
    summary = {
        "catalog": digest(args.catalog),
        "binary": digest(args.bin / "gj_reuse"),
        "dictionary": digest(args.dictionary) if args.dictionary else None,
        "templates": len(lib["names"]),
        "gj": gj,
    }
    if args.db:
        gw = SimpleNamespace(bin=args.bin, out=args.out / "glyphwiki")
        gw.out.mkdir()
        db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            units, parents, positions, dump = usage_cases(db, lib["names"])
        finally:
            db.close()
        (gw.out / "library.json").write_text(json.dumps(units))
        _, stats = assess(gw, parents, positions)
        summary["glyphwiki"] = {
            **stats,
            "dump": dump,
            "placements": len(positions),
            "templates": len(units["names"]),
        }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

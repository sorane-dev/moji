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


def usage_cases(db, names, families=BOXES | {DAY, WHITE}):
    """Use only unqualified encoded parents with a direct reference. Keep
    GlyphWiki's definitions separate from the GJ catalog, even for homonyms."""
    locations = {}
    for code in sorted(families):
        for n, i, child in db.execute(
            "SELECT parent,ordinal,part FROM placement WHERE part GLOB ?", (code + "*",)
        ):
            if re.fullmatch(r"u[0-9a-f]{4,5}", n) and family(child) == code:
                locations[n, i] = child

    return resolved_cases(db, [n for n in names if family(n) in families], locations)


def resolved_cases(db, patterns, locations):
    (dump,) = db.execute(
        "SELECT value FROM metadata WHERE key='dump_sha256'"
    ).fetchone()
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


def through(context):
    """A light touch on a serif should not veto a replacement. Look for the
    same neighbor reaching well beyond the overlap on both sides in both styles."""

    def substantial(view):
        return {
            idx
            for idx, (inside, on, outside) in zip(view["indices"], view["neighbors"])
            if on > 0 and min(inside, outside) * 2 >= on
        }

    return set.intersection(*(substantial(context[k]) for k in STYLES))


def decide(status, choices, geometry):
    """Operate only on representatives that passed the complete image checks."""
    if not choices or any(c["issues"] for c in choices):
        raise ValueError("expected quality-passing representatives")
    if status == "candidate":
        (c,) = choices
        if through(c["before"]) or through(c["after"]):
            return "boundary", "through", choices
        return status, "", choices

    forms = {family(c["trial"]["name"]) for c in choices}
    spans = {(c["trial"]["first"], c["trial"]["count"]) for c in choices}
    if forms == {DAY, WHITE}:
        wide = next(c for c in choices if family(c["trial"]["name"]) == WHITE)
        i = wide["trial"]["first"]
        if spans == {(i, 6), (i + 1, 5)} and wide["trial"]["count"] == 6:
            reasons = {leading(wide[k]) for k in ("before", "after")}
            return status, "shared" if "shared" in reasons else "nested", choices
    if len(spans) != 1 or not forms <= BOXES:
        return status, "", choices

    # Don't discard a different family that failed quality but tied in shape.
    tied = {
        family(g["name"])
        for g in geometry
        if (g["first"], g["count"]) in spans
        and g["rms"] <= max(c["trial"]["rms"] for c in choices) + 0.5
    }
    if tied != BOXES:
        return status, "", choices
    intent = box(choices[0]["before"])
    if intent not in BOXES:
        return status, intent, choices
    for c in choices:
        if family(c["trial"]["name"]) == intent:
            if box(c["after"]) != intent:
                return status, "changed", choices
            return "candidate", intent, [c]
    return status, "no_fit", choices


def resolve(args, cards, matches):
    by_id = reuse.unique(matches)
    jobs = []
    for card in cards.values():
        for c in card["choices"]:
            t = c["trial"]
            jobs.append({**card["job"], "region": [t["first"], t["count"]]})
            jobs.append({**c["job"], "region": [t["first"], 1]})
    layers = iter(reuse.run(args, "boundary", jobs))
    audit = []
    for n, card in cards.items():
        if not card["choices"]:
            continue
        for c in card["choices"]:
            c["before"], c["after"] = next(layers), next(layers)
        prior = card["balanced"]
        status, reason, picks = decide(prior, card["choices"], by_id[n]["geometry"])
        card["prior"], card["reason"] = prior, reason
        card["alternatives"] = [
            c for c in card["choices"] if all(c is not p for p in picks)
        ]
        for c in card["choices"]:
            audit.append(
                {
                    "id": n,
                    "trial": c["trial"],
                    "before": c["before"],
                    "after": c["after"],
                    "prior": prior,
                    "status": "alternative" if c in card["alternatives"] else status,
                    "reason": reason,
                }
            )
        card["balanced"], card["choices"] = status, picks
    save(args.out / "boundaries.jsonl", audit)


def propose(args, controls):
    args.fitter = args.bin / "crown_fit"
    data = reuse.prepare(args)
    matches = reuse.scan(args, data)
    cards = reuse.classify(data, matches, reuse.measure(args, data, matches))
    resolve(args, cards, matches)
    summary = reuse.stats(args, data, matches, cards, controls)
    summary["changes"] = {
        n: [c["prior"], c["balanced"], c["reason"]]
        for n, c in cards.items()
        if "prior" in c and c["prior"] != c["balanced"]
    }
    reuse.gallery(args, data, cards, summary)
    return summary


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
    p.add_argument(
        "--propose",
        action="store_true",
        help="also run the full GJ replacement experiment",
    )
    for name in ("index", "fonts", "subset"):
        p.add_argument("--" + name, type=Path)
    args = p.parse_args()
    if args.propose and not all((args.index, args.fonts, args.subset, args.dictionary)):
        p.error("--propose needs --index, --fonts, --subset and --dictionary")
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
    controls, gj = assess(args, jobs)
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
    if args.propose:
        summary["proposals"] = propose(args, controls)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

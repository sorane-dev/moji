"""Evaluate graph-based KAGE boundaries and a two-stage component dictionary."""

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import gj_reuse as reuse
from build_part_usage import ROOT, digest
from crown_missing import save
from crown_residual import write
from gj_boundary import BOXES, box, resolved_cases
from gj_reuse import family
from gj_scattered import maximal, pick, probes


def sample(db, names, primary):
    """One direct placement per family and tier, independent of fit or stroke type."""
    ranked = {}
    existing = {family(n) for n in primary}
    for name in names:
        code = family(name)
        tier = (
            "existing"
            if name in primary
            else "variant"
            if code in existing
            else "novel"
        )
        for parent, i in db.execute(
            "SELECT parent,ordinal FROM placement WHERE part=?", (name,)
        ):
            if not re.fullmatch(r"u[0-9a-f]{4,5}", parent):
                continue
            key = (tier, code)
            rank = hashlib.sha256(f"{parent}/{i}/{name}".encode()).hexdigest()
            if key not in ranked or rank < ranked[key][0]:
                ranked[key] = (rank, parent, i, name)
    locations = {}
    for tier in ("existing", "variant", "novel"):
        choices = sorted(v for (group, code), v in ranked.items() if group == tier)
        for _, parent, i, name in choices[:300]:
            locations[parent, i] = name
    return resolved_cases(db, names, locations)


def graph_cases(args, jobs, locations=None):
    hidden = reuse.run(args, "blind", jobs)
    cases = list(probes(hidden, locations))
    inputs = [{"id": str(n), "gid": 0, "kage": raw} for n, (_, raw) in enumerate(cases)]
    return [x for x, _ in cases], inputs


class Boundary:
    """Stable edges and the spatial extent of each entry, before matching."""

    def __init__(self, graph):
        self.links = defaultdict(set)
        self.strokes = set(graph["strokes"])
        self.boxes = graph["boxes"]
        for i, j, mincho, gothic in graph["edges"]:
            if mincho and gothic:
                self.links[i].add(j)
                self.links[j].add(i)

        # Every connected component is a provisional unit. Detached strokes
        # remain singletons and can take part in a multi-piece reference.
        self.component = {}
        for vertex in self.strokes:
            if vertex in self.component:
                continue
            group = set()
            pending = [vertex]
            while pending:
                i = pending.pop()
                if i not in group:
                    group.add(i)
                    pending.extend((self.links[i] & self.strokes) - group)
            for i in group:
                self.component[i] = group

    def closed(self, group):
        return all(self.component[i] <= group for i in group)

    def within(self, group, j):
        for style in (0, 1):
            rect = self.boxes[j][style]
            boxes = [self.boxes[i][style] for i in group]
            if not rect or not all(boxes):
                return False
            for axis in (0, 1):
                midpoint = (rect[axis] + rect[axis + 2]) / 2
                if (
                    not min(b[axis] for b in boxes)
                    <= midpoint
                    <= max(b[axis + 2] for b in boxes)
                ):
                    return False
        return True

    def split(self, h):
        group = h["indices"]
        members = set(group)
        for j in range(group[0] + 1, group[-1]):
            if (
                j in self.strokes
                and j not in members
                and self.links[j] & members
                and self.within(group, j)
            ):
                return True
        return False


def reason_to_stop(graph, primary_hits):
    if len(graph.strokes) < 3:
        return "short"
    if not primary_hits:
        return None
    best = pick(primary_hits)
    # A valid extension must cover the primary choice (all competing
    # groups if unresolved) and every direct stroke in their components.
    core = set().union(*(set(h["indices"]) for h in ([best] if best else primary_hits)))
    if any(set(h["indices"]) == graph.strokes for h in primary_hits):
        return "complete"
    closure = set().union(*(graph.component[i] for i in core))
    if (
        any(len(h["indices"]) == 12 for h in ([best] if best else primary_hits))
        or len(closure) > 12
        or max(closure) - min(closure) + 1 > 12 + 8
    ):
        return "too_large"
    return None


def staged(graph, primary_hits, hits, *, use_graph=True):
    first = pick(primary_hits)
    if not primary_hits:
        return pick(hits), "fallback" if hits else "empty"
    stop = reason_to_stop(graph, primary_hits)
    if use_graph and stop:
        return first, stop
    larger = pick(hits)
    if not larger:
        return first, "existing"
    group = set(larger["indices"])
    bases = [first] if first else primary_hits
    if not all(set(h["indices"]) < group for h in bases):
        return first, "existing"
    if larger["rms"] > min(h["rms"] for h in bases) + 0.5:
        return first, "weaker"
    if use_graph and not graph.closed(group):
        return None, "cut"
    return larger, "extended"


def resolve_boxes(args, groups, results):
    """Use the same empty/enclosed counter check as the earlier GJ study.
    Ask only when the unresolved maximal alternatives share exactly one span."""
    work = []
    cases = []
    for (job, hits), r in zip(groups, results):
        h = r["choices"]["graph"]
        r["choices"]["box"] = h
        if h or r["route"] == "cut" or not hits:
            continue
        opts = maximal(hits)
        near = [x for x in opts if x["rms"] <= opts[0]["rms"] + 0.5]
        if {family(x["name"]) for x in near} != BOXES:
            continue
        indices = near[0]["indices"]
        if len(indices) != 4 or any(x["indices"] != indices for x in near):
            continue
        work.append(
            {
                **job,
                "focus": [indices],
                "region": [indices[0], indices[-1] + 1 - indices[0]],
            }
        )
        cases.append((r, near))
    if not work:
        return
    for (r, near), ctx in zip(cases, reuse.run(args, "boundary", work)):
        intent = box(ctx)
        r["interior"] = intent
        r["choices"]["box"] = next(
            (x for x in near if family(x["name"]) == intent), None
        )


def lookup(args, inputs, lib, primary):
    # Control runs also collect the exhaustive alternative. This is a
    # selection experiment, not a speed comparison.
    graphs = reuse.run(args, "contacts", inputs)
    boundaries = [Boundary(g) for g in graphs]
    primary_args = SimpleNamespace(bin=args.bin, out=args.out / "primary")
    primary_args.out.mkdir()
    (primary_args.out / "library.json").write_text(
        json.dumps({"names": sorted(primary), "deps": lib["deps"]})
    )
    first = reuse.run(primary_args, "locate", inputs)
    pending = [
        i
        for i, g in enumerate(boundaries)
        if len(lib["names"]) > len(primary)
        and not reason_to_stop(g, first[i]["geometry"])
    ]
    pool = reuse.run(args, "locate", [inputs[i] for i in pending])
    pooled = dict(zip(pending, pool))
    all_results = (
        reuse.run(args, "locate", inputs) if len(lib["names"]) > len(primary) else first
    )
    results = []
    groups = []
    for i, graph in enumerate(boundaries):
        initial = first[i]["geometry"]
        full = all_results[i]["geometry"]
        if i in pooled and pooled[i]["geometry"] != full:
            raise ValueError("expanded lookup changed")
        if initial != [h for h in full if h["name"] in primary]:
            raise ValueError("primary match changed")
        extended = pooled.get(i, first[i])["geometry"]
        h, route = staged(graph, initial, extended)
        groups.append((inputs[i], initial or extended))
        variants = {
            "pooled": pick(full),
            "primary": pick(initial),
            "first_hit": pick(initial or full),
            "near": staged(graph, initial, full, use_graph=False)[0],
            "graph": h,
        }
        split = bool(h and graph.split(h))
        variants["gap_hold"] = None if split else h
        results.append(
            {
                "id": inputs[i]["id"],
                "route": route,
                "expanded": i in pooled,
                "split": split,
                "choices": variants,
                "geometry": full,
                "graph": graphs[i],
            }
        )
    resolve_boxes(args, groups, results)
    return results


def assess(args, jobs, locations, lib, primary):
    cases, inputs = graph_cases(args, jobs, locations)
    results = lookup(args, inputs, lib, primary)
    records = []
    for probe, r in zip(cases, results):
        row = {
            **probe,
            "indices": ",".join(map(str, probe["indices"])),
            "route": r["route"],
            "expanded": r["expanded"],
            "split": r["split"],
            "in_primary": probe["expected"] in primary,
        }
        for tag, h in r["choices"].items():
            row[tag] = (
                "held"
                if not h
                else "match"
                if (
                    h["indices"] == probe["indices"]
                    and family(h["name"]) == family(probe["expected"])
                )
                else "wrong"
            )
            if h and tag == "box":
                row["chosen"] = h["name"]
                row["selected_indices"] = ",".join(map(str, h["indices"]))
        records.append(row)
    write(args.out / "controls.tsv", records)
    summary = {}
    for mode in sorted({r["mode"] for r in records}):
        group = [r for r in records if r["mode"] == mode]
        summary[mode] = {
            "n": len(group),
            "in_primary": sum(r["in_primary"] for r in group),
            "expanded": sum(r["expanded"] for r in group),
            **{
                tag: dict(Counter(r[tag] for r in group))
                for tag in results[0]["choices"]
            },
        }
    return summary


def catalog(args, jobs, lib, primary):
    work = SimpleNamespace(out=args.out / "catalog", bin=args.bin)
    work.out.mkdir()
    (work.out / "library.json").write_text(json.dumps(lib))
    records = lookup(work, jobs, lib, primary)
    save(args.out / "decisions.jsonl", records)
    return {
        "n": len(jobs),
        "routes": dict(Counter(r["route"] for r in records)),
        "expanded": sum(r["expanded"] for r in records),
        "gap_risk": sum(r["split"] for r in records),
        "selected": sum(bool(r["choices"]["box"]) for r in records),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--catalog",
        type=Path,
        default=ROOT / "crates/moji-kage-editor/public/gj-catalog.json",
    )
    p.add_argument("--bin", type=Path, default=ROOT / "target/release/examples")
    p.add_argument("--dictionary", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--db", type=Path)
    args = p.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        p.error("choose an empty output directory")
    args.out.mkdir(exist_ok=True, parents=True)
    doc = json.loads(args.catalog.read_text())
    lib, primary, _ = reuse.library(
        doc, json.loads(args.dictionary.read_text()) if args.dictionary else []
    )
    (args.out / "library.json").write_text(json.dumps(lib))
    jobs = [
        {"id": item["glyphwiki_name"], "gid": 0, "kage": item["kage"]}
        for item in doc["items"]
        if not reuse.locked(item)
    ]
    summary = {
        "catalog": digest(args.catalog),
        "dictionary": digest(args.dictionary) if args.dictionary else None,
        "binary": digest(args.bin / "gj_reuse"),
        "names": len(lib["names"]),
        "primary": len(primary),
    }
    summary["real"] = catalog(args, jobs, lib, primary)
    summary["gj"] = assess(args, jobs, None, lib, primary)
    if args.db:
        gw = SimpleNamespace(out=args.out / "glyphwiki", bin=args.bin)
        gw.out.mkdir()
        db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            units, parents, positions, dump = sample(db, lib["names"], primary)
        finally:
            db.close()
        (gw.out / "library.json").write_text(json.dumps(units))
        summary["glyphwiki"] = {
            "dump": dump,
            "parents": len(parents),
            "positions": len(positions),
            **assess(gw, parents, positions, units, primary),
        }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

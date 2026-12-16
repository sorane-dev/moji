#!/usr/bin/env python3
"""Turn audited one-stroke edits into *temporary* full-catalog GJ trial builds.

An overlay on a root changes its provenance and can replace the catalog's
frozen component resolver with one from the current dump. Substitute only
the KAGE of the trial item in a private copy of --ai-catalog. Keep --overlay-kage
and all its public entries exactly as before. No review state is promoted.
"""

import argparse
import subprocess
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from definition_draft import ELIGIBLE, Review, digest, one
from finish_plan import read, require, save

CAT = Path("crates/moji-kage-editor/public/gj-catalog.json")
PATCHES = Path("data/public-kage-patches.json")
HANDS = ("regular", "light", "medium", "gothic")
FACES = {
    "ttf": ("ttf", "none"),
    "otf": ("otf", "auto"),
    "grid": ("ttf", "stem-grid"),
    "plain": ("otf", "none"),
}


def hashfile(p):
    h = sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def fixture(catalog, inputs):
    """Replay the original review. Tile numbers by themselves are not IDs."""
    cases = {}
    sources = []
    for path, checks in inputs:
        check = Review(catalog.read_bytes(), path.read_bytes(), checks.read_bytes())
        fmt = check.report["format"]
        sources.append(
            {"report": hashfile(path), "checks": hashfile(checks), "format": fmt}
        )
        for proposal in check.candidates():
            figure, tile = proposal["figure"], proposal["tile"]
            draft = check.draft(figure, tile)
            _, _, detail, raw = check.proof(figure, tile)
            require(detail["proof"]["improvements"], "no evidence")
            edit = draft["edit"]
            key = figure + "-" + digest(raw)
            change = {
                "id": key,
                "figure": figure,
                "name": proposal["name"],
                "cp": draft["studio"]["cp"],
                "source": digest(draft["before"]),
                "status": draft["status_before"],
                "entry": edit["entry"],
                "before": edit["before"],
                "after": edit["after"],
                "candidate": digest(raw),
            }
            case = cases.setdefault(
                key, {"change": change, "bridges": {}, "stable": [], "evidence": []}
            )
            require(change == case["change"], "inconsistent replays")
            for field, segments in detail["proof"]["bridges"].items():
                if field.split("/")[0] in HANDS and field.endswith(("/ttf", "/cff")):
                    require(
                        case["bridges"].setdefault(field, segments) == segments,
                        "different witnesses",
                    )
            case["evidence"].append({"source": len(sources) - 1, "tile": tile})
            for record in proposal["stable"]:
                if record[0] in HANDS and record not in case["stable"]:
                    case["stable"].append(record)
    require(cases, "empty proposal list")
    return {
        "schema": 1,
        "review_only": True,
        "catalog": hashfile(catalog),
        "sources": sources,
        "cases": [cases[k] for k in sorted(cases)],
    }


def grouping(items):
    """A trial volume can contain at most one distinct edit for each root."""
    grouped = defaultdict(list)
    seen = set()
    for case in items:
        c = case["change"]
        require(c["id"] not in seen, "duplicate proposal")
        seen.add(c["id"])
        grouped[c["name"]].append(c)
    require(grouped, "empty trial")
    return [
        {k: v[i] for k, v in grouped.items() if len(v) > i}
        for i in range(max(map(len, grouped.values())))
    ]


def edited(item, c):
    require(
        (item["glyphwiki_name"], item["figure_name"], item["provisional_codepoint_hex"])
        == (c["name"], c["figure"], c["cp"]),
        "source mismatch",
    )
    require(
        c["status"] == item["reviewer_status"] and c["status"] in ELIGIBLE,
        "ineligible source",
    )
    raw = item["kage"]
    require(c["source"] == digest(raw), "stale source")
    pos = c["entry"]
    lines = raw.split("$")
    require(
        type(pos) is int and 0 <= pos < len(lines) and lines[pos] == c["before"],
        "stale row",
    )
    fields = c["after"].split(":")
    require(
        fields[0] == c["before"].split(":")[0]
        and int(fields[0]) % 100 in {1, 2, 3, 4, 6, 7}
        and len(fields) == len(c["before"].split(":"))
        and c["after"] != c["before"]
        and not any(v in c["after"] for v in ("$", "\r", "\n")),
        "expected a local primitive",
    )
    for f in fields[1:3]:
        require(f.isdecimal(), "invalid head or tail")
    for f in fields[3:]:
        require(0 <= float(f) <= 200, "coordinate outside the em")
    lines[pos] = c["after"]
    out = "$".join(lines)
    require(
        digest(out) == c["candidate"] and c["id"] == c["figure"] + "-" + digest(out),
        "different trial",
    )
    return out


def earlier(pack):
    return {
        "generated_phase": "private-terminal-proof",
        "dependencies": pack["dependencies"],
        "items": [
            {
                k: item[k]
                for k in ("glyphwiki_name", "kage", "quality", "reviewer_status")
                if k in item
            }
            for item in pack["items"]
        ],
    }


def variant(pack, changes):
    result = earlier(pack)
    for name, c in changes.items():
        idx = one(
            i for i, row in enumerate(pack["items"]) if row["glyphwiki_name"] == name
        )
        row = result["items"][idx]
        row["kage"] = edited(pack["items"][idx], c)
        # The score and confidence for the unedited source no longer apply.
        row.pop("quality", None)
        row["reviewer_status"] = "needs_review"
    return result


def setup(catalog, edits, patches, dest):
    record = read(edits)
    require(not dest.exists(), "choose a fresh directory")
    require(
        record["schema"] == 1
        and record["review_only"] is True
        and record["catalog"] == hashfile(catalog),
        "different catalog",
    )
    public = {c["kage_name"] for c in read(patches)["patches"]}
    groups = grouping(record["cases"])
    pack = read(catalog)
    output = {
        "catalog": hashfile(catalog),
        "edits": hashfile(edits),
        "overlay": hashfile(patches),
        "batches": [],
    }
    for i, g in enumerate(groups, 1):
        require(g.keys().isdisjoint(public), "already overridden in public overlay")
        path = dest / f"unapproved-{i}.json"
        save(path, variant(pack, g))
        output["batches"].append(
            {"ids": [v["id"] for v in g.values()], "catalog": hashfile(path)}
        )
    save(dest / "trials.json", output)
    print("batches", list(map(len, groups)), flush=True)


def versions(dest, cli, dump, acgjm):
    return {
        k: hashfile(v)
        for k, v in {
            "trials": dest / "trials.json",
            "cli": cli,
            "dump": dump,
            "acgjm": acgjm,
            "mincho": Path("presets/mincho-v6.json"),
            "gothic": Path("presets/gothic-v4.json"),
        }.items()
    }


def build(dest, catalog, patches, cli, dump, acgjm, variants, hands, formats):
    trials = read(dest / "trials.json")
    require(
        hashfile(catalog) == trials["catalog"]
        and hashfile(patches) == trials["overlay"],
        "unexpected source files",
    )
    eligible = list(range(len(trials["batches"]) + 1))
    key = versions(dest, cli, dump, acgjm)
    for tag in variants or eligible:
        require(tag in eligible, "wrong trial index")
        data = dest / f"unapproved-{tag}.json" if tag else catalog
        if tag:
            require(
                hashfile(data) == trials["batches"][tag - 1]["catalog"],
                "different draft",
            )
        for hand in hands or HANDS:
            for label in formats or FACES:
                fmt, hint = FACES[label]
                folder = dest / str(tag) / hand
                folder.mkdir(parents=True, exist_ok=True)
                face = folder / (label + "." + fmt)
                ledger = folder / (label + ".json")
                stamp = folder / (label + "-done.json")
                if stamp.exists():
                    require(
                        read(stamp)
                        == {
                            "inputs": key,
                            "font": hashfile(face),
                            "manifest": hashfile(ledger),
                        },
                        "stale output",
                    )
                    continue
                require(
                    not face.exists() and not ledger.exists(), "unexpected output file"
                )
                gothic = hand == "gothic"
                args = [
                    cli,
                    "build-font",
                    "--dump",
                    dump,
                    "--acgjm",
                    acgjm,
                    "--set",
                    "gj",
                    "--verify",
                    "true",
                    "--ai-catalog",
                    data,
                    "--overlay-kage",
                    patches,
                    "--out",
                    face,
                    "--manifest",
                    ledger,
                    "--style",
                    "gothic" if gothic else "mincho",
                    "--params",
                    "presets/gothic-v4.json" if gothic else "presets/mincho-v6.json",
                    "--format",
                    fmt,
                    "--tt-hinting" if fmt == "ttf" else "--cff-hinting",
                    hint,
                ]
                if not gothic:
                    args += ["--weight", hand]
                print("proof", tag, hand, label, flush=True)
                subprocess.run(args, check=True)
                require(len(read(ledger)["volumes"]) == 1, "expected one GJ volume")
                save(
                    stamp,
                    {
                        "inputs": key,
                        "font": hashfile(face),
                        "manifest": hashfile(ledger),
                    },
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", type=Path, default=CAT)
    p.add_argument("--patches", type=Path, default=PATCHES)
    commands = p.add_subparsers(dest="task", required=True)
    d = commands.add_parser("record")
    d.add_argument("out", type=Path)
    d.add_argument("--proof", type=Path, action="append", nargs=2, required=True)
    q = commands.add_parser("prepare")
    q.add_argument("edits", type=Path)
    q.add_argument("dest", type=Path)
    b = commands.add_parser("build")
    b.add_argument("dest", type=Path)
    for k in ("cli", "dump", "acgjm"):
        b.add_argument("--" + k, required=True, type=Path)
    b.add_argument("--batch", type=int, action="append")
    b.add_argument("--hand", choices=HANDS, action="append")
    b.add_argument("--face", choices=tuple(FACES), action="append")
    a = p.parse_args()
    if a.task == "record":
        require(not a.out.exists(), "existing output")
        save(a.out, fixture(a.catalog, a.proof))
    if a.task == "prepare":
        setup(a.catalog, a.edits, a.patches, a.dest)
    if a.task == "build":
        build(
            a.dest,
            a.catalog,
            a.patches,
            a.cli,
            a.dump,
            a.acgjm,
            a.batch,
            a.hand,
            a.face,
        )

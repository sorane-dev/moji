"""Read only the five-source OFL build. Keep public numbers, aliases and GIDs distinct."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from fontTools.ttLib import TTFont
from noto_parts import check, sha

from ... import supplements
from ...components import gj_archive, gj_match, records
from ...repertoire import FACES
from .. import VERSION, build, coverage, package, regional, sources
from . import REGISTRY, SIZES, target


def verify(folder, upstream):
    """Validate an already built OFL package, including the release's source ledger."""
    data = folder / "DATA"
    path = folder / build.FONT
    qa = json.loads((folder / "QA.json").read_text(encoding="utf8"))
    check(
        qa["family"] == build.FAMILY
        and qa["version"] == VERSION
        and qa["filename"] == build.FONT
        and qa["plans"] == sources.TABLES
        and qa["sha256"] == sha(path),
        "Expected the matching Bunsen Mincho OFL Regular package",
    )
    paths = [
        upstream / filename
        for filename in (
            sources.CJK,
            regional.EARLIER_FILE,
            sources.LATIN,
            "IVD_Sequences.txt",
            *sources.EXTRA,
        )
    ]
    check(
        qa["input_sha256"] == {p.name: sha(p) for p in [*paths, sources.PAIRS]},
        "Changed OFL inputs",
    )
    sums = {}
    for line in (folder / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        digest, key = line.split("  ", 1)
        check(
            key not in sums
            and not Path(key).is_absolute()
            and ".." not in Path(key).parts
            and (folder / key).resolve().is_relative_to(folder.resolve())
            and sha(folder / key) == digest,
            "Invalid checksum " + key,
        )
        sums[key] = digest
    check(
        {
            build.FONT,
            "QA.json",
            "DATA/Serif.tsv",
            "DATA/unencoded.tsv",
            "OFL.txt",
            "NOTICE.txt",
        }
        <= sums.keys()
        and all(sums[k] == package.NOTICES[k] for k in ("OFL.txt", "NOTICE.txt")),
        "Incomplete source package",
    )
    coverage.verify_ledger(path, list(coverage.records(path)))
    with (data / "unencoded.tsv").open(encoding="utf8", newline="") as f:
        unencoded = list(csv.DictReader(f, delimiter="\t"))
    for i, face in enumerate(FACES):
        sources.verify_sources(
            ((r["method"], r["source"]) for r in unencoded if r["face"] == face), face
        )
        with TTFont(path, fontNumber=i, lazy=True) as ft:
            check(
                ft["name"].getDebugName(6) == build.names(i)[6]
                and ft["name"].getDebugName(13) == build.names(i)[13]
                and ft["OS/2"].usWeightClass == 400
                and ft["OS/2"].fsType == 0
                and ft["head"].unitsPerEm == 4096
                and len(ft.getGlyphOrder()) == SIZES[i]
                and not {"fvar", "gvar", "CFF ", "CFF2"} & set(ft.keys()),
                "Unexpected face " + face,
            )
    return qa


def input_rows(args):
    entries = gj_match.registry(args.upstream / supplements.ADMIN)
    if not args.proof:
        check(
            not args.decisions,
            "Provide the matching gj-refine results with the decisions",
        )
        return entries, {}, {}
    check(args.decisions, "Missing decisions")
    rows = gj_archive.read(args.proof, entries)
    check(rows.keys() == entries.keys(), "Expected the complete GJ inventory")
    votes = gj_archive.decisions(args.decisions, rows)
    selected = {k: rows[k] for k in sorted(votes) if votes[k]["decision"] == "採用"}
    check(selected, "No approved GJ figures")
    return entries, selected, votes


def revision(original, selected):
    proof = [(k, r["signature"]) for k, r in sorted(selected.items())]
    return hashlib.sha256(
        json.dumps([original, proof], separators=(",", ":")).encode()
    ).hexdigest()


def describe(r):
    parts = [f"{p['donor']} {p['region']} {p['cid']}" for p in r["recipe"]]
    if "patch" in r:
        parts.append(r["patch"]["label"])
    if "post" in r:
        parts.append("庭 JP cid16981")
    return " / ".join(parts)


def inventory(args, out, entries, selected):
    folder = out / "DATA"
    folder.mkdir()
    public = coverage.publications(args.lists, args.upstream / "IVD_Sequences.txt")
    check(public[2] == entries.keys(), "Changed set of GJ names")
    base = args.base / build.FONT
    path = folder / REGISTRY
    coverage.inventory(base, public, path)
    with path.open(encoding="utf8", newline="") as f:
        data = list(csv.DictReader(f, delimiter="\t"))
    for row in data:
        k = row["id"]
        row["off5_gid"] = target(FACES.index(k[:2]), int(row["gid"]))
        if k.startswith("GJ"):
            check(
                row["sequence"] == entries[k]["sequence"]
                and row["source"] == k
                and row["method"] == "gj-original",
                "Reassigned GJ drawing " + k,
            )
        if k in selected:
            r = selected[k]
            regions = {p["region"] for p in r["recipe"]}
            if "post" in r or "donor" in r.get("patch", {}):
                regions.add("JP")
            row.update(
                method="gj-noto-parts",
                source=describe(r),
                regional_sources=",".join(sorted(regions)),
            )
    check(
        len(data) == len({r["off5_gid"] for r in data}) == 68549,
        "Coalesced GJ/MJ identity",
    )
    fields = (
        "id",
        "sequence",
        "gid",
        "off5_gid",
        "method",
        "source",
        "regional_sources",
        "other_inputs",
    )
    records.table(path, fields, ([r[f] for f in fields] for r in data))
    records.lines(folder / "gj-parts.jsonl", selected.values())
    return data


def notices(folder, upstream, count):
    package.notices(folder, upstream)
    path = folder / "NOTICE.txt"
    notice = path.read_text(encoding="utf8")
    old = "The GJ drawings are adapted directly\nfrom the named administrative glyphs."
    check(old in notice, "Update the description of GJ provenance")
    notice = notice.replace(
        old,
        f"Of 9,420 GJ drawings, {count:,} are reconstructed from\nNoto Serif CJK components. The remainder are adaptations of the named\nadministrative glyphs.",
    )
    notice = notice.replace(
        "The collection and the companion MJ font",
        "All font files in this evaluation package",
    )
    path.write_text(
        notice
        + "\nBunsen Mincho OFL Civic. Local evaluation of a static two-face collection,\na single OFF fifth-edition face and document subsets, Regular 400.\n",
        encoding="utf8",
    )

"""Join exact layer changes with the two series of font checks.

Group names say *where a candidate came from*, never which weights passed.
Publish a draft only for weights where robust vector and grayscale evidence
agree on a specific location throughout their different perturbations.
"""

from collections import Counter
from argparse import ArgumentParser
import json
from pathlib import Path

from sources import hash_of
from .probe import PIN, LAB, CATALOG, DEFAULT
from .signals import lines, single, PROFILES
from .draft import FORMAT, digest, preview
from .hires import grade, matches, FORMATS
from .propose import replace

JOBS = LAB / "proposals"
FOLDERS = [("check", "stable"), ("expand", "selective")]


def normalized(cell, side):
    return dict(kind=cell["kind"], rect=[v * 128 / side for v in cell["rect"]])


def intersect(vector, grids):
    # Rectangles are only for localization. The topology checks happened
    # before matching, on the full glyph including unedited strokes.
    result = []
    for label, kind in vector["wide"]:
        row = vector["profiles"][label]
        for patch in row["raw"]["fixed"]:
            if patch["kind"] != kind:
                continue
            if not all(
                any(matches(patch, t) for t in row[mode]["fixed"])
                for mode in ("loose", "thicker", "thinner")
            ):
                continue
            if all(
                any(
                    matches(patch, normalized(cell, grid["side"]))
                    for cell in grid["test"][label][mode]["fixed"]
                )
                for grid in grids
                for mode in FORMATS
            ):
                note = dict(
                    profile=label, kind=kind, box=[round(v * 200 / 128, 3) for v in patch["rect"]]
                )
                if note not in result:
                    result.append(note)
    return result


def results(name):
    root = JOBS / name
    a, b = [single(root / file) for file in ("high.json", "challenge.json")]
    assert a["freetype"] == b["freetype"]
    rows = [x for x in single(root / "chosen.json") if x["selected"]]
    assert set(a["checks"]) == set(b["checks"]) == {r["gj"] for r in rows}
    vectors = single(root / "verified.json") if (root / "verified.json").exists() else None
    scores = Counter()
    native = Counter()
    posts = []
    for entry in rows:
        key = entry["gj"]
        g1, g2 = [d["checks"][key]["grids"] for d in (a, b)]
        grids = g1 + g2
        assert [(g["side"], g["phase"]) for g in grids] == [
            (256, 0.0),
            (512, 0.0),
            (512, 0.5),
            (384, 0.25),
            (768, 0.0),
            (1024, 0.75),
        ]
        score = grade(entry, grids)
        status = score["result"]
        evidence = []
        if status == "robust" and vectors is not None:
            vector = vectors[key]
            assert vector["buffered"] and not vector["risk"] and not vector["sensitive"]
            evidence = intersect(vector, grids)
        scores[status] += 1
        if entry["judge"]["accept"]:
            native[status] += 1
        posts.append((entry, score, evidence))
    return dict(
        n=len(rows),
        freetype=a["freetype"],
        grids=a["grids"] + b["grids"],
        native=dict(native),
        combined=dict(scores),
        verified=sum(bool(c) for _, _, c in posts) if vectors is not None else None,
    ), posts


def fields(raw):
    return {k: raw[k] for k in ("score", "iou", "status", "declared", "gaps", "topology")}


def record(row, item, score, evidence):
    raw = row["kage"]
    edit = item["edit"]
    revised = replace(raw, edit)
    return dict(
        gj=item["gj"],
        name=row["glyphwiki_name"],
        source=item["group"],
        edit=dict(
            sha256=digest(raw),
            resultSha256=digest(revised),
            entry=edit["entry"],
            point=edit["point"],
            shift=edit["shift"],
            **{"from": raw.split("$")[edit["entry"]], "to": edit["after"]},
        ),
        accept=item["judge"]["accept"],
        before=fields(item["baseline"]),
        after=fields(item["judge"]),
        evidence=evidence,
        warningsAdded=score["warningsAdded"],
    )


def collect(repo, only=False):
    catalog = repo / CATALOG
    glyphs = {r["figure_name"]: r for r in single(catalog)["items"]}
    assert hash_of(catalog) == single(LAB / "inputs.json")["inputs"]["gj-catalog.json"]
    records = []
    summary = {}
    for quick, full in FOLDERS:
        inputs = single(JOBS / quick / "chosen.json")
        old = lines(JOBS / quick / "local.jsonl")
        assert [t["gj"] for t in inputs] == [r["gj"] for r in old]
        tested = single(JOBS / full / "tested.json")
        focus = dict(
            queries=len(inputs),
            edits=sum(t["tested"] for t in inputs),
            shortlist=sum(t["shortlist"] for t in inputs),
            nativeRan=sum(bool(r["rounds"]) for r in old),
            nativeChanged=[r["gj"] for r in old if r["result"] != glyphs[r["gj"]]["kage"]],
            vectorPass=sum(t["buffered"] for t in tested),
        )
        assert focus["shortlist"] == len(tested)
        if not only:
            focus["first"], _ = results(quick)
        focus["second"], posts = results(full)
        for row, score, proof in posts:
            if proof:
                records.append(record(glyphs[row["gj"]], row, score, proof))
        summary[quick] = focus
    counts = Counter((r["accept"], e["profile"], e["kind"]) for r in records for e in r["evidence"])
    print(json.dumps(summary, indent=1))
    print(counts)
    records.sort(
        key=lambda x: (
            not any(t["profile"] == "regular" for t in x["evidence"]),
            not x["accept"],
            x["gj"],
        )
    )
    assert len({r["gj"] for r in records}) == len(records)
    plan = dict(
        format=FORMAT,
        engine=PIN,
        catalog=hash_of(catalog),
        profiles=PROFILES,
        status="unapproved",
        entryNumbering="zero-based KAGE entries including references",
        boxUnits="x0 y0 x1 y1 in KAGE 200; bounded white or missing mark, not edit point",
        warningsAddedUnits="total new unmatched regions at 6 grids x 4 profiles x 2 files",
        checks=summary,
        items=records,
    )
    return plan


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--only", action="store_true", help="diagnose vector shortlist, skip publishing")
    p.add_argument("--out", type=Path, default=LAB / "kage-review.json")
    o = p.parse_args()
    plan = collect(o.repo, o.only)
    if o.only:
        return
    raw = (o.repo / CATALOG).read_bytes()
    for item in plan["items"]:
        preview(plan, raw, item["gj"])
    o.out.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

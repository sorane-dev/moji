"""Is an earlier KAGE edit still helpful with generated terminals?

Use the same seven positions as weight.audit. The second model does not
have Light/Medium; report its Regular alongside the complete Book family.
Rebuild the unchanged Gothic control too. Never infer it from a Mincho pass.
"""

import json
import subprocess
from argparse import ArgumentParser
from collections import Counter
from tempfile import TemporaryDirectory

import cv2
import freetype as ft
import numpy as np
from sources import hash_of

from ..draft import amend
from ..hires import FORMATS, matches, placed, read_ref, unmatched
from ..review import normalized
from ..signals import ROOT, lines, locate, single
from ..weight.audit import WIDE, check
from ..weight.challenge import Target
from .fonts import (
    ACGJM,
    BINARY,
    BINS,
    CATALOG,
    DEFAULT,
    DEST,
    DUMP,
    GOTHIC,
    MINCHO,
    OVERLAY,
    ZIP,
    controls,
    font,
    params,
)
from .grids import DESIGNS
from .port import PIN
from .port import ROOT as PRESET

FOLDER = DEST / "shadows"
FILE = PRESET / "kage-review.json"
ROUTE = PRESET / "kage-routing.json"
RESULT = DEST / "routing.json"
FACES = (*DESIGNS, "gothic")
LABEL = {"light": "book-light", "regular": "book", "medium": "book-medium"}


def build(codes, plan, reuse):
    FOLDER.mkdir(parents=True, exist_ok=True)
    catalog = single(DEFAULT / CATALOG)
    rows = {r["figure_name"]: r for r in catalog["items"]}
    keys = []
    for r in plan["items"]:
        row = rows[r["gj"]]
        old = row["kage"]
        row["kage"] = amend(old, r["edit"])
        keys.append(r["gj"])
    assert len(keys) == len(set(keys)) == 67
    path = FOLDER / "private.json"
    path.write_text(
        json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    counts = {}
    for name in FACES:
        folder = FOLDER / name
        folder.mkdir(exist_ok=True)
        opt = params(name)
        if name == "gothic" and not reuse:
            (DEST / name).mkdir(exist_ok=True)
            for mode in FORMATS:
                base = font(name, "GJ", mode)
                assert hash_of(base) == hash_of(controls(name, "GJ", mode))
                subprocess.run(
                    [
                        BINS / "printed",
                        ROOT / "audit.jsonl",
                        ACGJM,
                        base,
                        DEST / name / mode,
                    ],
                    check=True,
                )
        if not reuse:
            args = [
                BINARY,
                "build-font",
                "--dump",
                DUMP,
                "--acgjm",
                ACGJM,
                "--ai-catalog",
                path,
                "--overlay-kage",
                DEFAULT / OVERLAY,
                "--params",
                DEFAULT / (GOTHIC if opt["gothic"] else MINCHO),
                "--style",
                "gothic" if opt["gothic"] else "mincho",
                "--set",
                "gj",
                "--verify",
                "true",
                "--out",
                folder / "GJ.ttf",
                "--weight",
                opt["weight"],
                "--finish",
                opt["finish"],
                "--otf",
            ]
            with (folder / "shadow.log").open("w") as f:
                subprocess.run(args, check=True, stdout=f, stderr=subprocess.STDOUT)
        record = single(DEST / (name + "-files.json"))
        assert record["archive"] == hash_of(ZIP) and record["binary"] == hash_of(BINARY)
        counts[name] = {}
        for mode in FORMATS:
            raw = font(name, "GJ", mode)
            assert record["files"][raw.name]["sha"] == hash_of(raw)
            edit = folder / ("GJ" + raw.suffix)
            counts[name][mode] = check(raw, edit, codes, keys, mode)
            assert counts[name][mode] == len(keys)
            if not reuse:
                subprocess.run(
                    [
                        BINS / "printed",
                        ROOT / "audit.jsonl",
                        ACGJM,
                        edit,
                        folder / mode,
                    ],
                    check=True,
                )
    return counts


def compare(a, b):
    good, bad = unmatched(a, b)
    return {"before": a, "after": b, "fixed": good, "added": bad}


def inspect(rows, keys):
    tests = [[128, 0.0], *WIDE]
    results = {key: [{} for _ in tests] for key in keys}
    refmask = np.memmap(ROOT / "pairs.u8", dtype="uint8", mode="r").reshape(
        -1, 128, 128
    )
    offset = 0
    refs = {}
    for r in rows:
        if r["gj"] in results:
            refs[r["gj"]] = refmask[offset]
        offset += 17 if r["was"] else 9
    for name in FACES:
        for mode in FORMATS:
            streams = [root / name / mode for root in (DEST, FOLDER)]
            masks = [
                np.memmap(p.with_suffix(".u8"), dtype="uint8", mode="r").reshape(
                    -1, 128, 128
                )
                for p in streams
            ]
            pre, post = [lines(p.with_suffix(".jsonl")) for p in streams]
            for i, (r, a, b) in enumerate(zip(rows, pre, post, strict=True)):
                assert r["name"] == a["name"] == b["name"]
                key = r["gj"]
                if key not in results:
                    assert a == b, key
                    continue
                x = locate(refs[key], masks[0][i], a)
                y = locate(refs[key], masks[1][i], b)
                results[key][0].setdefault(name, {})[mode] = compare(x, y)
    codes = {r["gj"]: r["cp"] for r in rows}
    with TemporaryDirectory() as tmp:
        ref = read_ref(tmp)
        for j, grid in enumerate(WIDE, 1):
            target = placed(ref, *grid)
            pairs = {}
            for name in FACES:
                for mode in FORMATS:
                    before = font(name, "GJ", mode)
                    after = FOLDER / name / ("GJ" + before.suffix)
                    pairs[name, mode] = (placed(before, *grid), placed(after, *grid))
            for key in keys:
                c = chr(codes[key])
                frame = Target(target.draw(c))
                for (name, mode), (a, b) in pairs.items():
                    x, y = frame.find(a.draw(c)), frame.find(b.draw(c))
                    results[key][j].setdefault(name, {})[mode] = compare(x, y)
            print(grid, len(keys), flush=True)
    return tests, results


def decide(item, previous, tests, values):
    target = item["evidence"][0]
    name = LABEL[target["profile"]]
    box = {"kind": target["kind"], "rect": [p * 128 / 200 for p in target["box"]]}
    risk = []
    seen = []
    wide = []
    for i, ((side, _), glyph) in enumerate(zip(tests, values, strict=True)):
        for label, modes in glyph.items():
            for fmt, notes in modes.items():
                if notes["added"]:
                    risk.append([i, label, fmt, len(notes["added"])])

        def count(group, what, side=side, glyph=glyph):
            return sum(
                any(matches(box, normalized(v, side)) for v in glyph[group][m][what])
                for m in FORMATS
            )

        for trace, group in [(seen, name), (wide, "wide")]:
            trace.append([count(group, k) for k in ("before", "fixed", "after")])

    def clean(series):
        return all(f == 2 and b == 0 for a, f, b in series)

    def absent(series):
        return not any(a for a, f, b in series)

    def verdict(alerts):
        if alerts:
            return "regression"
        if clean(seen):
            return "reproducible"
        if absent(seen):
            return "already"
        return "variable"

    action = verdict(risk)
    return {
        "gj": item["gj"],
        "profile": target["profile"],
        "kind": target["kind"],
        "box": target["box"],
        "prior": previous["action"],
        "book": verdict([r for r in risk if r[1] != "wide"]),
        "action": action,
        "passedBefore": item["accept"],
        "sites": seen,
        "wide": wide,
        "warnings": risk,
        "wideConsistent": clean(wide),
        "review": action == "reproducible" and item["accept"] and previous["strict"],
    }


def run(reuse):
    cv2.setNumThreads(1)
    rows = lines(ROOT / "audit.jsonl")
    codes = {r["gj"]: r["cp"] for r in rows}
    plan = single(FILE)
    prior = single(ROUTE)
    assert plan["engine"] == prior["pin"] == PIN and plan["catalog"] == hash_of(
        DEFAULT / CATALOG
    )
    assert prior["reviewSha"] == hash_of(FILE)
    previous = {q["gj"]: q for q in prior["decision"]["drafts"]}
    counts = build(codes, plan, reuse)
    tests, results = inspect(rows, previous.keys())
    (FOLDER / "verified.json").write_text(
        json.dumps(results, separators=(",", ":")) + "\n"
    )
    info = [
        decide(row, previous[row["gj"]], tests, results[row["gj"]])
        for row in plan["items"]
    ]
    groups = {
        k: dict(Counter(row[k] for row in info)) for k in ("prior", "book", "action")
    }
    print(groups)
    print(
        [
            (q["gj"], q["prior"], q["action"], q["review"])
            for q in info
            if q["review"] or q["action"] != q["prior"]
        ]
    )
    digest = {
        name: {fmt: hash_of(font(name, "GJ", fmt)) for fmt in FORMATS} for name in FACES
    }
    RESULT.write_text(
        json.dumps(
            {
                "format": "inklab-finish-routing-1",
                "pin": PIN,
                "archive": hash_of(ZIP),
                "reviewSha": hash_of(FILE),
                "originalRouting": hash_of(ROUTE),
                "freetype": ft.version(),
                "grids": tests,
                "files": digest,
                "changed": counts,
                "groups": groups,
                "status": "unapproved",
                "drafts": info,
            },
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--reuse", action="store_true")
    run(p.parse_args().reuse)

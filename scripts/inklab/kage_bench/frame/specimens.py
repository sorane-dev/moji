"""Collect ink used by the short report from the existing verified proofs.

No teacher shapes, private examples, full fonts or original page images
are included. Rebuild the PDF directly from the stored subset with the
separate report command. This module is only for changing the proofs.
"""

import json
import logging
from argparse import ArgumentParser
from pathlib import Path

from fontTools.ttLib import TTFont
from sources import hash_of

from .atlas import check, read
from .plates import proofs
from .teacher import HOME

PRESETS = Path("presets/ink-lab")
FRAME = PRESETS / "frame"
ROOT = HOME.parent


def specimens(root, regular):
    from .plates import pull

    volume = root / "volumes/ends"
    data = read(FRAME / "separate.json")
    marks = {}
    approved = []
    for proof in ("fixed/book-fixed", "proof/book"):
        p = root / "plans" / (proof + ".json")
        check(hash_of(p) == data["hashes"][proof], "different pen policy")
        approved.append(read(p)["allow"])
    check(
        data["hashes"]["test-scores.jsonl"] == hash_of(volume / "test-scores.jsonl"),
        "different measurement",
    )
    with (volume / "sample.jsonl").open() as f:
        for row in f:
            if row[2] not in "三永文丁力":
                continue
            c, k, program = json.loads(row)
            drawing = next(s for s in program["samples"] if s[0] == 0)
            check(all(k in policy for policy in approved), "non-approved specimen")
            _, base, cuts = drawing
            choices = [
                [i, kind, variants[0][1], variants[1][1]]
                for i, kind, _, variants in cuts
            ]
            marks[c] = {"name": k, "paths": base, "cuts": choices}
    check(set(marks) == set("三永文丁力"), "missing example")
    prior = read(FRAME / "selection.json")
    amount = proofs(root, prior, "ttf", "量", (1, 2))["量"]
    q = read(root / "frame/export/programs.json")["cases"]["GJ006632"]
    em, asc, src, *variants = q["frames"]["gothic/ttf"]
    picked = q["choices"][2]
    edit = picked["link"]["edit"]
    check(
        picked["tile"] == 57347
        and edit["entry"] == 21
        and "gothic/ttf" in picked["measure"]["up"],
        "different proposal",
    )
    draft = {
        "id": q["figure"],
        "stroke": edit["entry"] + 1,
        "old": edit["before"],
        "new": edit["after"],
        "box": q["focus"],
        "before": [em, asc, src],
        "after": [em, asc, variants[2]],
    }
    pair = {}
    for k in ("adaptive", "guarded"):
        obj = read(root / "forms/example-12" / (k + ".json"))
        s = obj["proof"]
        check(
            obj["omit"] == ord("排") and obj["trial"]["kage"] == s["root"],
            "different source",
        )
        check(
            all(bool(t["near"]) == (k == "adaptive") for t in s["review"]),
            "unexpected contact",
        )
        pair[k] = {
            "components": s["components"],
            "gothic": s["paths"][2],
            "root": s["root"],
            "score": obj["contact"],
        }
    metadata = read(regular)
    family = {}
    for i, (name, tag) in enumerate(
        zip(("light", "current", "medium"), ("-Light", "", "-Medium"), strict=True)
    ):
        path = root / "fonts/wd-pure" / ("BunsenMincho" + tag + "-MJ.ttf")
        check(
            metadata["checks"]["MJ.ttf"]["sha256"][i] == hash_of(path),
            "wrong printed weight",
        )
        with TTFont(path, lazy=True) as font:
            sample = {c: pull(font, c) for c in "丁永十鬱"}
            check(font["OS/2"].usWeightClass == 300 + i * 100, "different OS/2 data")
        family[name] = {
            "specimen": sample,
            "dense": metadata["proofs"][name + ".ttf"]["kanji_25_plus"],
            "ivs": metadata["proofs"][name + ".ttf"]["ivs"],
        }
    for summary in metadata["checks"].values():
        check(
            [z["ppem"] for z in summary["checks"]] == [24, 192, 512]
            and all(
                z["tested"] > 0 and not z["reversed"] and not z["weightLoss"]
                for z in summary["checks"]
            ),
            "weight validation",
        )
    return {
        "scope": "KAGE proof drawings only, original, fixed and conditional. Font samples use unhinted TTF curves. The preview subset is independent of the static weights.",
        "strokes": marks,
        "proposal": draft,
        "pair": pair,
        "family": family,
        "amount": amount,
        "stock": metadata["source"],
        "weightChecks": hash_of(regular),
        "drawing": hash_of(volume / "sample.jsonl"),
        "programs": hash_of(root / "frame/export/programs.json"),
        "measurements": {
            str(path.relative_to(PRESETS)): hash_of(path)
            for path in [
                FRAME / "selection.json",
                FRAME / "separate.json",
                FRAME / "grafts.json",
                PRESETS / "parts/extra-air.json",
                PRESETS / "parts/test-air.json",
            ]
        },
    }


if __name__ == "__main__":
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    p = ArgumentParser(description=__doc__)
    p.add_argument("weights", type=Path)
    p.add_argument("--out", type=Path, default=FRAME / "report-ink.json")
    options = p.parse_args()
    info = specimens(ROOT, options.weights)
    options.out.write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n")
    print(options.out, options.out.stat().st_size)

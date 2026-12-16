"""Transfer tests from plain uXXXX roots to the actual Bunsen MJ volume.

Set INKLAB_KAGE_WORK to a *separate* working directory, not the earlier
study's folder. 'roots' takes the map from the stock TTF + its native audit.
'pair' requires trace-mincho and checks every unrounded proposal digest
against that variant's quality-audit before measuring any held-out tips.
"""

import argparse
import json
import logging
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from sources import CHARS, hash_of

from . import pairs
from .reference import HOME, MODELS

VARIANTS = {
    "book": (0, 0),
    "wide": (0, 1),
    "book-light": (-1, 0),
    "book-medium": (1, 0),
}
ROLES = ["scale", "left", "right", "hook"]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def store(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    )


def roots(audit, font):
    letters = "".join(CHARS.values())
    mapping = {}
    with (audit / "current" / "quality_glyphs.jsonl").open() as f:
        for row in map(json.loads, f):
            if row["source"] == "Ipamj" and "_" not in row["cp"]:
                c = chr(int(row["cp"].removeprefix("U+"), 16))
                if c in letters:
                    check(
                        c not in mapping and row["kind"] == "post_jmj",
                        "ambiguous MJ target",
                    )
                    mapping[c] = row["name"]
    check(
        len(mapping) == len(set(mapping.values())) == len(letters),
        "incomplete MJ coverage",
    )
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    with TTFont(font) as source:
        cmap = source.getBestCmap()
        check(
            all(
                name.replace("jmj-", "mj") == cmap[ord(c)]
                for c, name in mapping.items()
            ),
            "name/cmap mismatch",
        )
    HOME.mkdir(parents=True, exist_ok=True)
    store(HOME / "roots.json", mapping)
    print("verified", len(mapping), "MJ names in", font.name)


def pair(audit, reference):
    check(
        HOME.resolve() != reference.resolve().parent,
        "keep the original experiment separate",
    )
    expected = read(HOME / "roots.json")
    stamps = {k: read(audit / k / "quality_stamps.json") for k in VARIANTS}
    matched = set()
    with (
        (HOME / "sample.jsonl").open() as stream,
        (HOME / "source.jsonl").open("w") as source,
        (HOME / "exam.jsonl").open("w") as exam,
    ):
        for c, name, data in map(json.loads, stream):
            check(
                c not in matched and expected.get(c) == name, "wrong or repeated sample"
            )
            check(set(data["stamps"]) == set(VARIANTS), "absent hand")
            for k, v in data["stamps"].items():
                check(stamps[k][name] == v, f"native fingerprint mismatch: {name}/{k}")
            matched.add(c)
            slim = []
            rows = data["samples"]
            for w, _, cuts in rows:
                slim.append([w, [[i, k, feat, None] for i, k, feat, _ in cuts]])
                for _, _, _, designs in cuts:
                    for d in designs:
                        # measure.row also accepts an unguarded proposal. The
                        # volume trace contains only guarded layers; we never
                        # score or report this unused fourth column here.
                        d.append(None)
            source.write(
                json.dumps([c, slim], ensure_ascii=False, separators=(",", ":")) + "\n"
            )
            if c not in CHARS["train"]:
                exam.write(
                    json.dumps([c, rows], ensure_ascii=False, separators=(",", ":"))
                    + "\n"
                )
    check(matched == expected.keys(), "missing traced glyphs")
    print("verified", len(matched) * len(stamps), "native fingerprints")
    pairs.DATA = reference
    data = pairs.load_source()
    for extra in (False, True):
        for src in MODELS:
            pairs.gather(data, src, extra)


def panel(rows, names, policies):
    who = sorted({r[0] for r in rows})
    assert set(who) <= names.keys()
    k = np.array([r[3] for r in rows])
    dist = np.array([np.asarray(r[-1])[:3, 0] for r in rows])
    decisions = np.array([r[-2] == "Changed" for r in rows])
    masks = {"all": np.ones(len(rows), bool)}
    for name, allowed in policies.items():
        masks[name] = np.array([names[r[0]] in allowed for r in rows])
    summaries = {}
    for name, take in masks.items():
        # Keep *all* sites in the denominator. Unselected roots return to
        # exactly their previous weight. Also show a paired fixed control
        # subject to the same mask; this mask favours the contextual pen.
        v = dist.copy()
        v[~take, 1:] = v[~take, 0, None]

        def describe(selection, v=v, take=take):
            values = v[selection]
            delta = values[:, 2] - values[:, 0]
            return {
                "count": int(selection.sum()),
                "applied": int((take & selection & decisions).sum()),
                "means": values.mean(0).tolist(),
                "better": int((delta < 0).sum()),
                "equal": int((delta == 0).sum()),
                "worse": int((delta > 0).sum()),
            }

        by_role = {key: describe(k == i) for i, key in enumerate(ROLES)}
        summaries[name] = {
            "roles": by_role,
            "total": describe(np.ones(len(k), bool)),
            "macro": np.array([x["means"] for x in by_role.values()]).mean(0).tolist(),
        }
    return {"matched": len(who), "results": summaries}


def tables(plans, policy, output):
    mappings = read(HOME / "roots.json")
    report = {
        "names": len(mappings),
        "columns": ["base", "fixedSameRoots", "context"],
        "samplesSha256": hash_of(HOME / "sample.jsonl"),
        "hashes": {},
        "data": {},
    }
    for split in ("test", "extra", "dev"):
        path = HOME / (split + "-scores.jsonl")
        if not path.is_file():
            continue
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        labels = CHARS["val" if split == "dev" else split]
        check(all(r[0] in labels for r in rows), "wrong split")
        report["data"][split] = item = {"chars": len(labels), "modes": {}}
        for name, (w, mode) in VARIANTS.items():
            masked = {}
            for rule in policy:
                path = plans / rule / (name + ".json")
                if path.exists():
                    masked[rule] = read(path)["allow"].keys()
                    report["hashes"][rule + "/" + name] = hash_of(path)
            part = [r for r in rows if r[1] == w and r[4] == mode]
            if not part:
                continue
            doc = panel(part, mappings, masked)
            item["modes"][name] = doc
            for rule, r in doc["results"].items():
                print(
                    split,
                    name,
                    rule,
                    len(part),
                    np.round(r["macro"], 3),
                    r["total"]["applied"],
                )
    store(output, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True, dest="action")
    for cmd, fields in [
        ("roots", ["audit", "font"]),
        ("pair", ["audit", "reference"]),
        ("tables", ["plans", "output"]),
    ]:
        parser = sub.add_parser(cmd)
        for field in fields:
            parser.add_argument(field, type=Path)
        if cmd == "tables":
            parser.add_argument("policy", nargs="*")
    a = p.parse_args()
    if a.action == "roots":
        roots(a.audit, a.font)
    elif a.action == "pair":
        pair(a.audit, a.reference)
    else:
        tables(a.plans, a.policy, a.output)

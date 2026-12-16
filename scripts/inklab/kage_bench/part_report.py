"""Profile coverage, TTF parity, vertical links and IVS separability."""

import csv
import json
from collections import Counter

from fontTools.ttLib import TTFont
import numpy as np
import shapely as sh

from sources import hash_of
from .clearance import tree, parts
from .component import HOME
from .probe import LAB, GOTHIC, IPAMJ, ACGJM, PIN, DEFAULT, OVERLAY
from .signals import single, lines, PROFILES, TAGS
from .readback import pair, BINS, SCRIPTS
import subprocess


def load_tsv(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def difference(older, fresh):
    before, now = map(np.array, (older, fresh))
    return dict(
        before=before.sum().item(),
        current=now.sum().item(),
        up=int(np.sum(now > before)),
        down=int(np.sum(now < before)),
    )


def spread(seq):
    return [float(x) for x in np.round(np.percentile(seq, [0, 5, 50, 95, 100]), 6)]


def direct(folder, group):
    # All three roof components have a vertical meeting the following bridge.
    path = folder / (group + ".jsonl")
    file = next((folder / "before/regular").glob("*-" + group + ".parts.json"))
    subprocess.run([BINS / "seams", LAB, DEFAULT / GOTHIC, file, path], check=True)


def joins():
    points = {p: [] for p in PROFILES}
    for group in ("MJ", "GJ"):
        for raw in (HOME / (group + ".jsonl")).open():
            event = json.loads(raw)
            key = PROFILES[event["profile"]]
            old, now = event["ink"]
            for source, x, y in zip(event["parts"], old, now, strict=True):

                def edge(pair):
                    p, q = [sh.union_all(list(parts(tree(contours), False))) for contours in pair]
                    assert not p.is_empty and not q.is_empty
                    return (p.distance(q), p.intersection(q).area)

                points[key].append([source["short"], source["long"], *edge(x), *edge(y)])
    summaries = {}
    for k, values in points.items():
        a, b, prev, u, next_, v = np.asarray(values).T
        summaries[k] = dict(
            n=len(values),
            short=spread(a),
            past=spread(b),
            open=difference(prev > 0, next_ > 0),
            overlap=difference(u > 1.0e-5, v > 1.0e-5),
            contactArea=difference(u, v),
            areaBefore=spread(u),
            areaNow=spread(v),
            gapBefore=spread(prev),
            gapNow=spread(next_),
        )
    return summaries


def compare(before, current, rows):
    with TTFont(before) as a, TTFont(current) as b:
        assert a.getGlyphOrder() == b.getGlyphOrder()
        for t in ["cmap", "hmtx", "vmtx", "OS/2", "name"]:
            assert a.reader[t] == b.reader[t], (current, t)

        def pieces(font):
            gids = font["loca"].locations
            glyf = font.reader["glyf"]
            return [glyf[x:y] for x, y in zip(gids, gids[1:])]

        actual = {i for i, (u, v) in enumerate(zip(pieces(a), pieces(b), strict=True)) if u != v}
        requested = {r["gid"] for r in rows}
        assert actual <= requested
        return dict(
            numGlyphs=a["maxp"].numGlyphs,
            changed=len(actual),
            silent=len(requested - actual),
            control=hash_of(current),
            variant=hash_of(before),
        )


def features(data):
    fields = {}
    for name in ("declared", "near", "iou", "soft", "n", "paper", *TAGS):

        def values(stage, key=name):
            for r in data:
                q = r[stage]
                yield q["topology"][key] if key in TAGS else q[key]

        fields[name] = difference(list(values("reverted")), list(values("current")))
    return fields


def analyze(label, measure):
    folder = HOME / "before" / label
    proof = {}
    records = {}
    stats = {}
    for group, source in [("MJ", IPAMJ), ("GJ", ACGJM)]:
        baseline = pair(label, group, "ttf")
        control = HOME / "stock" / label / baseline.name
        assert hash_of(baseline) == hash_of(control)
        variant = folder / baseline.name
        trace = variant.with_suffix(".parts.json")
        edits = single(trace)["parents"]
        table = folder / (group + ".jsonl")
        if measure:
            subprocess.run(
                [BINS / "parts_audit", trace, source, baseline, variant, table], check=True
            )
        docs = lines(table)
        assert set(edits) == {q["post"] for q in docs}
        proof[group] = compare(variant, control, docs)
        records.update(edits)
        stats.update({r["post"]: r for r in docs})
    details = {}
    for post, item in records.items():
        assert not item["fallbacks"] and not item["same"]
        for m in item["matches"]:
            assert m["resolved"] == m["requested"] and m["target"] == m["target_resolved"]
        details[post] = dict(
            glyph=item["name"],
            matches=item["matches"],
            stretch=item["stretch"],
            optional=item["opt"],
        )
    hit = Counter(k for it in records.values() for k in {m["resolved"] for m in it["matches"]})
    expected = {
        a["kage_name"]: a["affected_targets"]
        for a in single(DEFAULT / OVERLAY)["patches"]
        if a["affected_targets"] > 1
    }
    assert hit == expected
    a = load_tsv(folder / "pairs.tsv")
    b = load_tsv(LAB / "gj" / ("ttf-" + SCRIPTS[label] + ".tsv"))
    assert len(a) == len(b) == 8261
    changed = []
    ids = {x["gid"] for key, x in stats.items() if key.startswith("mj")}
    coverage = 0
    for left_item, r in zip(a, b, strict=True):
        assert all(left_item[k] == r[k] for k in ["base", "a", "b", "ref", "left", "right"])
        touched = bool({int(left_item["left"]), int(left_item["right"])} & ids)
        coverage += int(touched)
        if left_item == r:
            continue
        assert touched
        changed.append(
            dict(
                pair=[left_item["base"], left_item["a"], left_item["b"]],
                before=float(left_item["ink"]),
                current=float(r["ink"]),
            )
        )
    ivs = dict(
        total=len(b),
        covered=coverage,
        changed=len(changed),
        collapsed=difference(
            [q["collapsed"] == "true" for q in a], [q["collapsed"] == "true" for q in b]
        ),
        greatest=max([0.0] + [abs(x["before"] - x["current"]) for x in changed]),
    )
    summary = dict(
        byPart=hit,
        occurrences=Counter(m["resolved"] for p in records.values() for m in p["matches"]),
        targets=len(stats),
        depth=Counter(len(m["via"]) for t in details.values() for m in t["matches"]),
        stretched=sum(x["stretch"] for x in details.values()),
        optional=sum(x["optional"] for x in details.values()),
        variants=sum(len(x["ivs"]) for x in records.values()),
        tables=proof,
        metrics=features(list(stats.values())),
        ivs=ivs,
    )
    return summary, details


def run(measure):
    if measure:
        for group in ["MJ", "GJ"]:
            direct(HOME, group)
    data = dict(pin=PIN, overlay=hash_of(DEFAULT / OVERLAY), seams=joins())
    for label in ["regular", "gothic"]:
        q, rows = analyze(label, measure)
        if "parents" in data:
            assert rows == data["parents"]
        else:
            data["parents"] = rows
        data[label] = q
    file = HOME / "summary.json"
    file.write_text(json.dumps(data, indent=1, sort_keys=True, allow_nan=False) + "\n")
    print(hash_of(file), len(data["parents"]))


if __name__ == "__main__":
    from argparse import ArgumentParser

    p = ArgumentParser(description=__doc__)
    p.add_argument("--reuse", action="store_true")
    run(not p.parse_args().reuse)

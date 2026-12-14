"""Audit against withheld impressions only after the drafts are immutable.

Compare on identical character/face queries. A 14+2 query uses at most 16
distinct characters. Selecting references over many different queries costs
more than a single, fixed alphabet of 16. Report both counts explicitly.
"""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

import numpy as np

from cast_data import PROBES
from cast_proofs import folder, read
from identity import Retrieval
from kana_data import family
from legacy import FONTS
from metrics import interval
from print_data import matrix, indices, Face, REF
from score_roles import assessment
from sources import ROOT, FACES, fonts, hash_of

SUMMARY = [
    "iou",
    "area_pp",
    "pixel_mae",
    "face_pp",
    "counter_pp",
    "center",
    "vertical",
    "horizontal",
    "right",
    "right5",
    "gap_error",
    "combined",
    "robust",
    "cross_error",
    "lost_counter",
    "merged",
    "split",
    "added",
    "lost",
]
CONTROL = [
    "bare",
    "stock",
    "placed",
    "affine",
    "hint",
    "field",
    "free",
    "light",
    "traced",
    "intact",
    "uniform",
    "legacy",
    "fused",
]
METRICS = ["iou", "area_pp", "right", "cross_error", "gap_error", "robust"]


def average(values, mask=slice(None)):
    return {k: round(float(np.mean(v[mask])), 7) for k, v in values.items() if k in SUMMARY}


def compare_probes(file, read_set, goals, characters):
    # Full raster equality catches distinct GIDs sharing the same ink.
    face = Face(file)

    def digest(x):
        return sha256(x.tobytes()).digest()

    cache = {digest(face.draw(c)): c for c in sorted(read_set)}
    same = [
        (c, cache[digest(x)]) for c, x in zip(characters, goals, strict=True) if digest(x) in cache
    ]
    return len(cache), same


def references(root, name, group, split, chars):
    result = {}
    idx = indices(chars)
    if split != "gallery":
        assert set(chars).isdisjoint(REF)
        with np.load(root / ("press-proof-" + group) / (name + ".npz")) as z:
            lookup = {j: i for i, j in enumerate(z["idx"])}
            result["intact"] = z["budget"][[lookup[i] for i in idx]]
        if (name in FONTS or group == "final") and split == "test":
            parent = root / "fused-test"
            letters = read(parent / "summary.json")["chars"]
            pos = [letters.index(c) for c in chars]
            with np.load(parent / (name + ".npz")) as z:
                for k in ["uniform", "fused", "legacy"]:
                    if k in z:
                        result[k] = z[k][pos]
                assert np.array_equal(z["target"][pos], matrix(root, name)[idx, ..., 0])
    result["real"] = matrix(root, name)[idx, ..., 0]
    if not result["real"].any((1, 2)).all():
        raise ValueError("The target font lacks a test glyph")
    return result


def score(root, path, group, split, name, reader):
    entry = read(path / (name + ".json"))
    rows = entry["rows"]
    with np.load(path / (name + ".npz")) as z:
        estimates = dict(z)
    source = root / "cast-episodes" / (group + "-" + split) / (name + ".npz")
    assert hash_of(source) == entry["inputs"]["support"]
    with np.load(source) as z:
        chars = "".join(v["char"] for v in rows)
        assert chars == "".join(z["queries"][: len(rows)])
        requested = set(PROBES) | {i["char"] for v in rows for i in v["items"]}
        assert requested <= set(z["read"])
        if not entry["inputs"]["limit"]:
            assert requested == set(z["read"])
    estimates.update(references(root, name, group, split, chars))
    target = estimates["real"]
    assert not requested & set(chars)
    distinct, aliases = compare_probes(fonts(root)[name], requested, target, chars)
    # Exclude equal ink anywhere in the union of the support panels,
    # including a glyph that was used only for a different request.
    # Do this for every method, without changing any already sealed draft.
    total = len(chars)
    if aliases:
        keep = [i for i, c in enumerate(chars) if c not in dict(aliases)]
        print("identical ink, excluded", name, aliases, flush=True)
        if not keep:
            raise ValueError("no independent impressions remain")
        rows = [rows[i] for i in keep]
        chars = "".join(r["char"] for r in rows)
        estimates = {k: v[keep] for k, v in estimates.items()}
        target = estimates["real"]
        assert not compare_probes(fonts(root)[name], requested, target, chars)[1]
    tb = np.array([v["ids"][0] == "⿱" for v in rows])
    traced = np.array([any(i["traced"] for i in v["items"]) for v in rows])
    cuts = np.array([i["traced"] for v in rows for i in v["items"]])
    seen = np.array([v["count"] for v in rows])
    assert seen.max() <= 16
    meta = read(source.parent / "inputs.json")
    report = dict(
        n=len(chars),
        before_ink_check=total,
        aliases=aliases,
        requested=meta["requested"],
        eligible=meta["eligible"],
        tb=int(tb.sum()),
        chars=chars,
        covered=len(chars) / meta["requested"],
        references=len(requested),
        unique_ink=distinct,
        max_per_letter=int(seen.max()),
        mean_per_letter=float(seen.mean()),
        mean_new=float(seen.mean() - 14),
        traced=int(traced.sum()),
        traced_parts=int(cuts.sum()),
        family=family(name),
        scores={},
    )
    values = dict(tb=tb, traced=traced, count=seen)
    q = {"chars": np.array(list(chars))}
    for k, x in estimates.items():
        v = assessment(q, dict(ink=x, valid=np.ones(len(chars), bool)), target, reader)
        if group == "final":
            # IPAex is itself the retrieval database.
            for key in ["label", "rank", "right", "right5", "margin", "similarity", "robust"]:
                v.pop(key, None)
        subsets = dict(all=np.ones(len(chars), bool), tb=tb, lr=~tb, traced=traced, exact=~traced)
        report["scores"][k] = {t: average(v, mask) for t, mask in subsets.items() if mask.any()}
        values.update({k + "_" + field: y for field, y in v.items()})
    np.savez_compressed(path / (name + "-scores.npz"), **values)
    report["proof"] = hash_of(path / (name + ".json"))
    (path / (name + "-scores.json")).write_text(
        json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )
    return report


def aggregate(path, entries, names, character=False):
    families = defaultdict(list)
    raw = []
    for name in names:
        label = entries[name]["family"]
        families[label].append(name)
        raw.append(entries[name])
    common = [k for k in raw[0]["scores"] if all(k in x["scores"] for x in raw)]
    sample = {g: list(v) for g, v in families.items()}
    if character:
        assert len({e["chars"] for e in raw}) == 1
        blobs = []
        for n in names:
            with np.load(path / (n + "-scores.npz")) as z:
                blobs.append(dict(z))

    def collect(k, m):
        if character:
            return np.mean([b[k + "_" + m].astype("float64") for b in blobs], axis=0)
        return np.array(
            [
                np.mean([entries[f]["scores"][k]["all"][m] for f in faces])
                for faces in sample.values()
            ]
        )

    values = {k: {m: collect(k, m) for m in raw[0]["scores"][k]["all"]} for k in common}
    scores = {k: average(v) for k, v in values.items()}
    pairs = {}
    for test in ["pressure", "field", "open", "light", "traced", "transfer"]:
        if test not in values:
            continue
        for ref in CONTROL:
            if ref not in values or ref == test:
                continue
            delta = {}
            for field in METRICS:
                if field not in values[test] or field not in values[ref]:
                    continue
                change = values[test][field] - values[ref][field]
                delta[field] = dict(mean=round(float(change.mean()), 7), ci=interval(change))
            pairs[test + "_minus_" + ref] = delta
    return dict(
        n=sum(q["n"] for q in raw),
        denominator=sum(q["requested"] for q in raw),
        unit="character" if character else "family",
        units=len(raw[0]["chars"]) if character else len(sample),
        names=names,
        families=sample,
        scores=scores,
        differences=pairs,
    )


def run(root, group, split, out, names, reuse):
    path = out or folder(root, group, split)
    complete = names is None
    names = names or FACES[group]
    if complete:
        confirmed = read(path / "ready.json")
        for n in names:
            assert confirmed[n] == hash_of(path / (n + ".json"))
            assert read(path / (n + ".json"))["impressions"] == hash_of(path / (n + ".npz"))
    reader = Retrieval(root)
    start = monotonic()
    entries = {}
    for name in names:
        cached = path / (name + "-scores.json")
        if reuse and cached.exists() and read(cached)["proof"] == hash_of(path / (name + ".json")):
            record = read(cached)
        else:
            record = score(root, path, group, split, name, reader)
        entries[name] = record
        print(
            name,
            record["n"],
            "traced",
            record["traced"],
            "read",
            record["references"],
            {k: round(a["all"]["iou"], 4) for k, a in record["scores"].items()},
            round(monotonic() - start, 1),
            flush=True,
        )
    groups = {"pooled": aggregate(path, entries, names)}
    if group == "test" and split == "test" and set(FONTS) <= set(names):
        groups["biz"] = aggregate(path, entries, FONTS, True)
    if group == "final" and complete:
        groups["ipa"] = aggregate(path, entries, names, True)
    report = dict(group=group, split=split, names=entries, groups=groups)
    target = "summary.json" if complete else "partial.json"
    (path / target).write_text(
        json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--group", choices=["val", "test", "final"], default="test")
    ap.add_argument("--split", choices=["val", "test", "gallery"], default="test")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--names", nargs="+")
    run(**vars(ap.parse_args()))

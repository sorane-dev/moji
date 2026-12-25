"""Train an offline uroko classifier and compare it with the terminal audit."""

import argparse
import io
import json
import re
import unicodedata
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from gj_cursive import RECORDED, VISUAL
from scipy.stats import beta
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

BASE = re.compile(r"u([0-9a-f]{4,6})(?:-|$)")
WHOLE_ALIAS = re.compile(r"99:0:0:0:0:200:200:([^:$]+)(?::0)*$")


def read_radicals(archive):
    radicals = {}
    with ZipFile(archive) as zf:
        for member in zf.namelist():
            if not member.startswith("Unihan_") or not member.endswith(".txt"):
                continue
            with zf.open(member) as raw:
                for line in io.TextIOWrapper(raw, encoding="utf-8"):
                    fields = line.split()
                    if len(fields) >= 3 and fields[1] == "kRSUnicode":
                        # A fixed primary radical avoids grouping unrelated families
                        # via secondary indexing entries.
                        radicals[int(fields[0].removeprefix("U+"), 16)] = int(
                            fields[2].split(".")[0].rstrip("'")
                        )
    if not radicals:
        raise ValueError("the Unihan archive contains no radical assignments")
    return radicals


def family_links(dump):
    links = {}
    with dump.open(encoding="utf-8") as stream:
        for line in stream:
            fields = line.split("|", 2)
            if len(fields) != 3:
                continue
            name, parent, definition = (field.strip() for field in fields)
            # u3013 is GlyphWiki's placeholder for an unassigned related glyph.
            alias = WHOLE_ALIAS.fullmatch(definition)
            related = set()
            if BASE.match(parent) and parent != "u3013" and parent != name:
                related.add(parent)
            if alias and alias[1] != name:
                related.add(alias[1])
            if related:
                links[name] = related
    return links


def family_codes(name, links):
    pending = [name]
    visited = set()
    codes = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        pending.extend(links.get(name, ()))
        if match := BASE.match(name):
            base = f"u{match[1]}"
            code = int(match[1], 16)
            if code <= 0x10FFFF:
                normalized = unicodedata.normalize("NFKC", chr(code))
                codes.add(ord(normalized) if len(normalized) == 1 else code)
            if base != name:
                pending.append(base)
    return codes


def split_controls(controls, links, radicals):
    parents = {}

    def root(key):
        while key in parents:
            key = parents[key]
        return key

    keys_by_id = {}
    radicals_by_id = {}
    skipped = Counter()
    for row in controls:
        name = row["id"]
        if int(name[2:]) in RECORDED | VISUAL:
            skipped["cursive"] += 1
            continue
        codes = family_codes(f"jgj-{name[2:]}", links)
        assigned_radicals = {radicals[code] for code in codes if code in radicals}
        if not assigned_radicals:
            skipped["radical_unassigned"] += 1
        radicals_by_id[name] = assigned_radicals
        keys = {("family", code) for code in codes} | {
            ("definition", sha256(row["uroko"][field].encode()).hexdigest())
            for field in ("definition", "original_definition")
        }
        keys_by_id[name] = keys
        roots = sorted({root(key) for key in keys})
        parents.update({key: roots[0] for key in roots[1:]})

    groups = defaultdict(list)
    for name, keys in keys_by_id.items():
        group_roots = {root(key) for key in keys}
        (group,) = group_roots
        groups[group].append(name)

    radical_counts = Counter(
        radical for numbers in radicals_by_id.values() for radical in numbers
    )
    fractions = {"train": 0.6, "calibration": 0.2, "test": 0.2}
    load = Counter()
    radical_partition = {}
    # Allocation depends only on radical counts, never on labels.
    for radical, count in sorted(
        radical_counts.items(), key=lambda item: (-item[1], item[0])
    ):
        split = min(fractions, key=lambda key: (load[key] + count) / fractions[key])
        radical_partition[radical] = split
        load[split] += count

    assigned = {}
    for names in groups.values():
        known = [name for name in names if radicals_by_id[name]]
        partitions = {
            radical_partition[radical]
            for name in known
            for radical in radicals_by_id[name]
        }
        if len(partitions) > 1:
            skipped["family_crosses_radical_partitions"] += len(known)
        elif known:
            (split,) = partitions
            assigned.update(dict.fromkeys(known, split))

    counts = Counter(assigned.values())
    if set(counts) != set(fractions):
        raise ValueError("too few independent components for three partitions")
    split_by_key = defaultdict(set)
    for name, split in assigned.items():
        for key in keys_by_id[name] | {
            ("radical", number) for number in radicals_by_id[name]
        }:
            split_by_key[key].add(split)
    if any(len(splits) != 1 for splits in split_by_key.values()):
        raise ValueError("a family, radical or expanded definition crosses partitions")

    return assigned, {
        "skipped": dict(skipped),
        "counts": dict(counts),
        "groups": len(groups),
        "largest_group": max(map(len, groups.values())),
        "radical_partitions": radical_partition,
        "keys": dict(Counter(key[0] for key in split_by_key)),
    }


def arrays(rows):
    expected = np.array([row["expected"] for row in rows])
    geometry = np.array([row["uroko"]["geometry"] for row in rows])
    combined = np.array(
        [row["uroko"]["geometry"] + row["uroko"]["visual"] for row in rows]
    )
    return expected, geometry, combined


def structure(rows, old, new):
    return np.array([row["uroko"][f"structure_{old}_to_{new}"] for row in rows])


def metrics(edits, labels, new):
    positive = labels == new
    recovered = int(np.count_nonzero(edits & positive))
    changed = int(np.count_nonzero(edits & ~positive))
    positives = int(np.count_nonzero(positive))
    negatives = len(labels) - positives
    if min(positives, negatives) == 0:
        raise ValueError("a comparison requires positive and negative controls")
    return {
        "recovered": recovered,
        "positive": positives,
        "recovery": recovered / positives,
        "changed": changed,
        "negative": negatives,
        "false_change": changed / negatives,
        "false_change_upper_95": (
            float(beta.ppf(0.95, changed + 1, negatives - changed))
            if changed < negatives
            else 1.0
        ),
    }


def calibrate(scores, allowed, labels, new):
    negative = labels != new
    negatives = np.count_nonzero(negative)
    # Include ties in the decision. Select the loosest threshold that keeps
    # at most half a percent of calibration negatives editable.
    risk_scores = np.sort(scores[allowed & negative])[::-1]
    budget = int(0.005 * negatives)
    if len(risk_scores) <= budget:
        return 0.5
    return max(0.5, float(np.nextafter(risk_scores[budget], np.inf)))


def compare(calibration, test, calibration_scores, test_scores):
    cal_labels = np.array([row["expected"] for row in calibration])
    test_labels = np.array([row["expected"] for row in test])
    results = {}
    for old, new in ((0, 2), (2, 0)):
        cal_scores = calibration_scores if new == 2 else 1 - calibration_scores
        scores = test_scores if new == 2 else 1 - test_scores
        cal_allowed = structure(calibration, old, new)
        allowed = structure(test, old, new)
        cutoff = calibrate(cal_scores, cal_allowed, cal_labels, new)
        baseline = np.array(
            [
                row["repair_choice" if row["expected"] == new else "clean_choice"]
                == new
                for row in test
            ]
        )
        chosen = scores >= cutoff
        context = np.array([row["uroko"][f"context_{old}_to_{new}"] for row in test])
        results[f"{old}_to_{new}"] = {
            "threshold": cutoff,
            "calibration": metrics(
                (cal_scores >= cutoff) & cal_allowed, cal_labels, new
            ),
            "current_rule": metrics(baseline, test_labels, new),
            "context_with_structure_check": metrics(
                context & allowed, test_labels, new
            ),
            "model": metrics(chosen & allowed, test_labels, new),
            "model_without_structure_check": metrics(chosen, test_labels, new),
        }
    return results


def evaluate(audit, dump, unihan):
    controls = [row for row in audit["controls"] if row["kind"] == "uroko"]
    if not controls or any("uroko" not in row for row in controls):
        raise ValueError("run gj_terminal_audit with --uroko-features first")
    if len({row["id"] for row in controls}) != len(controls):
        raise ValueError("expected one uroko control per glyph")
    if {row["expected"] for row in controls} != {0, 2}:
        raise ValueError("expected the binary uroko terminal codes")
    assigned, split_summary = split_controls(
        controls, family_links(dump), read_radicals(unihan)
    )
    partitions = {
        split: [row for row in controls if assigned.get(row["id"]) == split]
        for split in ("train", "calibration", "test")
    }
    y, geometry, combined = arrays(partitions["train"])
    _, cal_geometry, cal_combined = arrays(partitions["calibration"])
    _, test_geometry, test_combined = arrays(partitions["test"])
    results = {}
    for name, model, train, calibration, test in (
        (
            "geometry_logistic",
            LogisticRegression(),
            geometry,
            cal_geometry,
            test_geometry,
        ),
        (
            "local_patch_mlp",
            MLPClassifier(hidden_layer_sizes=(32,), max_iter=300, random_state=133),
            combined,
            cal_combined,
            test_combined,
        ),
    ):
        pipeline = make_pipeline(StandardScaler(), model)
        pipeline.fit(train, y)
        results[name] = compare(
            partitions["calibration"],
            partitions["test"],
            pipeline.predict_proba(calibration)[:, 1],
            pipeline.predict_proba(test)[:, 1],
        )
        if name == "geometry_logistic":
            scaler = pipeline.named_steps["standardscaler"]
            weights = model.coef_[0] / scaler.scale_
            geometry_model = {
                "weights": weights.tolist(),
                "intercept": float(model.intercept_[0] - weights @ scaler.mean_),
                "threshold_0_to_2": results[name]["0_to_2"]["threshold"],
                "threshold_2_to_0": results[name]["2_to_0"]["threshold"],
            }
    return {
        "phase": audit["phase"],
        "split_summary": split_summary,
        "partitions": assigned,
        "results": results,
        "geometry_model": geometry_model,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("--dump", type=Path, required=True)
    parser.add_argument("--unihan", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(json.loads(args.audit.read_text()), args.dump, args.unihan)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

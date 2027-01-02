"""Re-run the exact checklist on the two registered figures on a proof site.

These tests use 160 ppem, unlike the independently normalized structural
screen. KAGE is shown in the browser as a separate witness. It never votes
on the expected shape. Do not promote matching tests to visual sign-off.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import freetype as ft
from bunsen_gothic.gothic_quality import render
from noto_parts import check, sha

from ... import figure_checks as fc
from ...repertoire import sequence
from . import cache


def fingerprint():
    """A change to any measurement or rendering code invalidates its cache."""
    base = Path(fc.__file__).parent
    paths = sorted(base.glob("figure_*.py")) + [
        base / "components" / name for name in ("recognizer.py", "model.py")
    ]
    files = [cache.profile(), sha(Path(__file__)), *(sha(p) for p in paths)]
    return hashlib.sha256("".join(files).encode()).hexdigest()


def signature(item, outline):
    fields = [item.figure, item.codes, item.component, item.probe, outline]
    return hashlib.sha256(repr(fields).encode()).hexdigest()


def decision(a, b):
    if any(state == "blank" for _, state in (a, b)):
        return "blank"
    if any(state == "check" for _, state in (a, b)):
        return "check"
    if a[1] == b[1] == "match":
        return "match"
    return "uncertain"


def observe(item, face, gid):
    image = render(face, gid, 160, pad=4, baseline=145)
    return fc.measure(item, image) if image.any() else ("", "blank")


def read(path):
    if not path or not path.is_file():
        return {}
    blob = path.read_bytes()
    digest, _, body = blob.partition(b"\n")
    check(hashlib.sha256(body).hexdigest().encode() == digest, "Invalid part cache")
    return json.loads(body)


def write(path, results):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        f = Path(tmp) / "parts"
        body = json.dumps(results, sort_keys=True).encode()
        f.write_bytes(hashlib.sha256(body).hexdigest().encode() + b"\n" + body)
        os.replace(f, path)


def measure(faces, specs, checks, keys, output, folder):
    """Each row of parts.tsv accounts for one measured figure, including IVS."""
    cv2.setNumThreads(1)
    profile = fingerprint()
    path = folder / ("parts-" + profile + ".cache") if folder else None
    saved = read(path)
    seen = {}
    samples = [ft.Face(str(faces[k][0]), index=faces[k][1]) for k in ("ipa", "om")]
    counts = Counter()
    number = hits = 0
    results = {}
    strings = {}

    def caption(item, value):
        text = fc.caption(item, value).strip() or "判別保留"
        return strings.setdefault(text, len(strings))

    with (output / "parts.tsv").open("w", encoding="utf8", newline="") as t:
        w = csv.writer(t, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                "figure",
                "sequence",
                "component",
                "expected",
                "probe",
                "status",
                "ipa_gid",
                "ofl_gid",
                "ipa",
                "ofl",
                "ipa_result",
                "ofl_result",
                "OFL_SHA256",
            ]
        )
        for i, (label, code, a, _, b) in enumerate(specs):
            item = checks.get(label)
            if not item or not item.probe:
                continue
            check(
                code == item.codes and label.startswith("MJ"),
                "Unknown checklist input " + label,
            )
            key = signature(item, keys[i])
            if key in saved:
                first, second = saved[key]
                hits += 1
            else:
                first = observe(item, samples[0], a)
                second = observe(item, samples[1], b)
            seen[key] = first, second
            status = decision(first, second)
            number += len(fc.probes(item.probe))
            counts[status] += 1
            results[label] = [status, caption(item, first[0]), caption(item, second[0])]
            w.writerow(
                [
                    label,
                    sequence(code),
                    item.component,
                    item.expected,
                    item.probe,
                    status,
                    a,
                    b,
                    first[0],
                    second[0],
                    first[1],
                    second[1],
                    faces["om"][2],
                ]
            )
    check(
        len(results) == sum(bool(item.probe) for item in checks.values()),
        "Incomplete part tests",
    )
    if path and (len(results) != hits or len(saved) != len(results)):
        write(path, seen)
    print(
        "Part checks:",
        len(results),
        "figures,",
        number,
        "tests,",
        hits,
        "reused,",
        dict(counts),
        flush=True,
    )
    summary = {
        "figures": len(results),
        "tests": number,
        "status": dict(counts),
        "ppem": 160,
        "checklist": sha(fc.TABLE),
        "profile": profile,
    }
    return {"summary": summary, "captions": list(strings), "observed": results}

"""Join prior visual passes to a fresh scan, independently of user notes.

A review identifies the figure, sequence, reference pair and the outline /
advance actually examined. A changed outline needs another look. Nothing in
this table converts a visual pass or a local measurement into acceptance.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from noto_parts import check

from ...figure_checks import forms
from ...repertoire import sequence
from . import cache, changes

TABLE = Path(__file__).with_name("reviewed.tsv")
FIELDS = ("figure", "sequence", "action", "signature")
ACTIONS = {"seen", "0.006", "0.007", "ink-0.007"}


def read(path=TABLE):
    records = {}
    with path.open(encoding="utf8", newline="") as fp:
        it = csv.reader(fp, delimiter="\t")
        check(tuple(next(it, ())) == FIELDS, "Wrong visual review header")
        for label, code, action, signature in it:
            check(
                re.fullmatch(r"MJ[0-9]{6}", label) and label not in records,
                f"Duplicate or invalid review {label}",
            )
            check(
                action in ACTIONS and re.fullmatch(r"[a-f0-9]{64}", signature),
                f"Invalid review {label}",
            )
            records[label] = code, action, signature
    return records


def reconcile(specs, keys, records, checks):
    joined = {}
    for i, (label, code, *_gids) in enumerate(specs):
        if label not in records and label not in checks:
            continue
        part, expected, probe = "", "", ""
        action = ""
        if label in checks:
            item = checks[label]
            check(code == item.codes, f"Changed figure sequence {label}")
            part, expected, probe = item.component, item.expected, item.probe
        if label in records:
            spelling, action, signature = records[label]
            check(sequence(code) == spelling, f"Changed review input {label}")
            if action in ("0.006", "0.007"):
                check(expected, f"No shape description for {label}")
            if keys[i] != signature:
                action = "recheck"
        joined[label] = [action, part, expected, probe]
    check(joined.keys() == records.keys() | checks.keys(), "Unrecognized review figure")
    return joined


def attach(faces, specs, output, baseline=None):
    keys = {
        i: digest.hex()
        for name in ("om", "og")
        for i, digest in cache.outlines(faces, name, specs)
    }
    records = read()
    checks = forms()
    joined = reconcile(specs, keys, records, checks)
    delta = changes.audit(baseline, faces, specs, joined, output) if baseline else None
    with (output / "reviews.tsv").open("w", encoding="utf8", newline="") as fp:
        w = csv.writer(fp, delimiter="\t", lineterminator="\n")
        w.writerow(
            [
                *FIELDS,
                "component",
                "expected",
                "probe",
                "prior_action",
                "prior_signature",
                "OFL_SHA256",
            ]
        )
        for i, (label, code, *_) in enumerate(specs):
            if label in joined:
                action, *rest = joined[label]
                prior = records.get(label, ("", "", ""))
                w.writerow(
                    [
                        label,
                        sequence(code),
                        action,
                        keys[i],
                        *rest,
                        *prior[1:],
                        faces["om"][2],
                    ]
                )
    return joined, delta, checks, keys

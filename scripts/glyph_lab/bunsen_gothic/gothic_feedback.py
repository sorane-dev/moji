"""Read offline review decisions. A human approval cannot cancel any failed check."""

from __future__ import annotations

import json
import re

if __package__:
    from .gothic_data import digest
else:
    from gothic_data import digest

SCHEMA = "bunsen-gothic-review-1"


def decisions(path, counts, *, base, candidate=None):
    """Only follow-up lists may use another revision of the same baseline."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("schema") != SCHEMA
        or data.get("base") != base
        or not isinstance(data.get("candidate"), str)
        or not re.fullmatch("[a-f0-9]{64}", data["candidate"])
        or (candidate is not None and data["candidate"] != candidate)
        or not isinstance(data.get("records"), list)
        or not data["records"]
    ):
        raise ValueError("Missing decisions or review for a different build")
    entries = {}
    for row in data["records"]:
        if not isinstance(row, dict) or any(
            type(row.get(k)) is not int for k in ("face", "gid", "weight", "size")
        ):
            raise ValueError("Invalid review record")
        key = face, gid = row["face"], row["gid"]
        if (
            key in entries
            or not 0 <= face < len(counts)
            or not 0 < gid < counts[face]
            or row.get("verdict") not in ("pass", "fix")
            or not 300 <= row["weight"] <= 700
            or not 8 <= row["size"] <= 256
            or not isinstance(row.get("note"), str)
            or len(row["note"]) > 400
        ):
            raise ValueError("Invalid or duplicate review decision")
        entries[key] = row
    return entries


def review_status(paths, counts, base, candidate):
    """Report the union of all requested fixes. Do not include private notes."""
    seen = set()
    failed = set()
    hashes = []
    for path in paths:
        expected = digest(path)
        records = decisions(path, counts, base=base, candidate=candidate)
        if expected != digest(path):
            raise ValueError("Review changed while checking it")
        hashes.append(expected)
        seen.update(records)
        failed.update(key for key, row in records.items() if row["verdict"] == "fix")
    return {"sources": hashes, "reviewed": len(seen), "fix": sorted(failed)}

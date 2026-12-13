"""Prepare a versioned mixed-script run from the frozen full benchmark."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gj_cursive import RECORDED, VISUAL


def route(row):
    if row["active"] == "False":
        return "blank"
    if row["source"] == "GJ":
        number = int(row["ref"][2:])
        return (
            "recorded" if number in RECORDED else "visual" if number in VISUAL else "gj"
        )
    if row["level"] in ("1", "2", "3", "4"):
        return "jis"
    if "_" in row["cp"]:
        return "ivs"
    cp = int(row["cp"].removeprefix("U+"), 16)
    if 0x1B001 <= cp <= 0x1B11E:
        return "kana"
    if any(
        a <= cp <= b
        for a, b in [
            (0x3400, 0x4DBF),
            (0x4E00, 0x9FFF),
            (0xF900, 0xFAFF),
            (0x20000, 0x2EE5F),
            (0x2F800, 0x2FA1F),
            (0x30000, 0x3347F),
        ]
    ):
        return "han"
    return "layout"


def prepare(root, approvals, out):
    with (root / "site/comparison.csv").open() as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 70204:
        raise ValueError("incomplete reference")
    approved = {
        r["glyph"]: r["candidate"]
        for r in json.loads(approvals.read_text())["items"]
        if r["status"] == "approved"
    }
    if len(approved) != 9:
        raise ValueError("expected the nine frozen decisions")
    for directory in ("chunks", "inputs", "previous"):
        (out / directory).mkdir(parents=True, exist_ok=True)
    for n in range(275):
        file = f"{n:03}.json"
        raw = (root / "chunks" / file).read_bytes()
        (out / "chunks" / file).write_bytes(raw)
        entries = json.loads(raw)
        previous = json.loads((root / "renders" / file).read_bytes())
        if len(entries) != len(previous):
            raise ValueError(file)
        for j, (e, m) in enumerate(zip(entries, previous)):
            r = rows[n * 256 + j]
            if not (
                m["id"] == r["kage"] == e["kage"]
                and e["cp"] == r["cp"]
                and str(m["gid"]) == e["gid"]
            ):
                raise ValueError(file)
            e["route"] = route(r)
            if e["src"] == "1" and e["route"] != "blank":
                item = approved.pop("jgj-" + r["ref"][2:], None)
                if item:
                    if (
                        item["standard"] != {k: e[k] for k in ("raw", "deps")}
                        or item["cp"] != e["cp"]
                        or str(item["gid"]) != e["gid"]
                    ):
                        raise ValueError("approval no longer matches " + r["ref"])
                    e["approved"] = item["brush"]["paths"]
        (out / "inputs" / file).write_text(json.dumps(entries, separators=(",", ":")))
        (out / "previous" / file).write_text(
            json.dumps([m.get("brush") for m in previous], separators=(",", ":"))
        )
    if approved:
        raise ValueError("unused approvals")


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))

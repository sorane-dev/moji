"""Bind the previous GJ experiment to exactly the same definitions and GIDs."""

import json
import sys
from pathlib import Path


def save(root, trim, terminals):
    original = {r["kage"]: r for r in json.loads((trim / "inputs.json").read_text())}
    saved = {}
    with (terminals / "audit.jsonl").open() as f:
        for line in f:
            row = json.loads(line)
            name = row["id"]
            if name in saved or original[name]["cp"] != row["cp"]:
                raise ValueError(name)
            saved[name] = (
                row.get("terminal_brush") or row.get("hook_brush") or row["base_brush"]
            )
    folder = root / "saved"
    folder.mkdir(exist_ok=True)
    for chunk in sorted((root / "chunks").glob("*.json")):
        picks = {}
        for row in json.loads(chunk.read_text()):
            if row["src"] != "1" or row["cp"] == "U+0020":
                continue
            name = "jgj-" + row["ref_diff"][2:]
            if any(
                original[name][key] != row[key] for key in ("cp", "gid", "raw", "deps")
            ):
                raise ValueError(f"stale GJ: {name}")
            picks[row["gid"]] = saved.pop(name)
        (folder / chunk.name).write_text(json.dumps(picks, separators=(",", ":")))
    if saved:
        raise ValueError("unused brushes")


if __name__ == "__main__":
    save(*map(Path, sys.argv[1:]))

"""Map the public GJ catalog to the reference half of each Fit-Gap sprite pair."""
import csv
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "site"
data = root / "public/fit-gap/data"
sprite = json.loads((data / "meta.json").read_text())["sprite"]
if (sprite["tile_size"], sprite["pairs_per_sheet"], sprite["cols"]) != (128, 32, 4):
    raise ValueError("Review engine needs 128px tiles in sheets of 4 x 8 pairs")
with (data / "index.tsv").open() as f:
    slots = {row["kage"]: n for n, row in enumerate(csv.DictReader(f, delimiter="\t"))
             if row["kage"].startswith("jgj-")}
catalog = json.loads((root / "public/kage-editor/gj-catalog.json").read_text())
targets = {item["figure_name"]: [slots[item["glyphwiki_name"]],
                                hashlib.sha256(item["kage"].encode()).hexdigest()]
           for item in catalog["items"]}
# A representative placement per part. Retain a second placement for
# frequent parts within the bounded search. High confidence is not approval.
placements = {}
for item in catalog["items"]:
    if item["reviewer_status"] == "high_confidence":
        for entry in item["kage"].split("$"):
            if entry.startswith("99:"):
                placements.setdefault(entry.split(":")[7], []).append(entry)
parts = []
for rank in (0, 1):
    for entries in sorted(placements.values(), key=len, reverse=True):
        if len(entries) > rank:
            entries.sort(key=lambda s: tuple(map(float, s.split(":")[3:7])))
            parts.append(entries[len(entries) // (2 if rank == 0 else 4)])
(root / "generated").mkdir(exist_ok=True)
(root / "generated/targets.json").write_text(json.dumps({
    "phase": catalog["generated_phase"], "targets": targets,
    "parts": list(dict.fromkeys(parts))[:256], "dependencies": catalog["dependencies"]
}))
print(f"Indexed {len(targets)} review targets")

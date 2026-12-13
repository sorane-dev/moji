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
(root / "generated").mkdir(exist_ok=True)
(root / "generated/targets.json").write_text(json.dumps({
    "phase": catalog["generated_phase"], "targets": targets
}))
print(f"Indexed {len(targets)} review targets")

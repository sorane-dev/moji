"""Attach versioned assessment results without changing KAGE or reviewer state."""

import csv
import hashlib
import json
import sys
from pathlib import Path

from snapshot import VERSION


def prepare(root, base, out):
    with (root / "site/comparison.csv").open() as f:
        rows = {
            r["ref"].upper(): r
            for r in csv.DictReader(f)
            if r["route"] in ("gj", "visual", "recorded")
        }
    if len(rows) != 9420:
        raise ValueError("GJ coverage")
    out.mkdir(parents=True, exist_ok=True)
    packs = {}
    for kind in ("catalog", "showcase"):
        name = f"gj-{kind}.json"
        pack = json.loads((base / name).read_text())
        if pack["generated_phase"] != "GJ-2026-12-13.3":
            raise ValueError("expected the original KAGE catalog")
        pack["render_snapshot"] = {
            "version": VERSION,
            "path": "/fit-gap/mixed/",
            "pixel_size": 256,
            "threshold": 128,
            "source": "glyphwiki:0435d7ba6152",
            "reference": "acgjm-20260818",
        }
        for item in pack["items"]:
            row = rows[item["figure_name"]]
            n, j = divmod(int(row["index"]), 256)
            source = json.loads((root / "chunks" / f"{n:03}.json").read_bytes())[j]
            if (row["kage"], row["cp"]) != (
                item["glyphwiki_name"],
                item["provisional_codepoint_hex"],
            ):
                raise ValueError(row["ref"])
            if row["kind"] == "post_jgj":
                if item["figure_name"] not in ("GJ001808", "GJ002662", "GJ006030"):
                    raise ValueError("unexpected GlyphWiki override")
                item["render_fit"] = {"source": "glyphwiki", "applies_to_item": False}
                continue
            if source["raw"] != item["kage"] or source["kage"] != row["kage"]:
                raise ValueError("stale KAGE " + row["ref"])
            item["render_fit"] = {
                "source": "catalog",
                "applies_to_item": True,
                "sha256": hashlib.sha256(item["kage"].encode()).hexdigest(),
                "method": row["method"],
                "standard_iou": round(float(row["standard_ipa"]), 6),
                "selected_iou": round(float(row["selected_ipa"]), 6),
                "structure_gap": int(row["selected_gap"]),
                "original_error": bool(row["original_error"]),
                "url": "/fit-gap/mixed/?q=" + item["figure_name"],
            }
        packs[name] = pack
    for name, pack in packs.items():
        (out / name).write_text(
            json.dumps(pack, ensure_ascii=False, separators=(",", ":"))
        )


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))

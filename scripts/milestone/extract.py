"""Freeze each Fit-Gap row together with its complete local KAGE dependency set."""

import csv
import hashlib
import json
import sys
from pathlib import Path


def extract(data, out):
    meta = json.loads((data / "meta.json").read_text())
    step = meta["sprite"]["detail_shard_size"]
    if (
        hashlib.sha256((data / "index.tsv").read_bytes()).hexdigest()
        != "73be665bcfe979890c77da1225d44a8c1b96b717bc7b8d85992a952b2e89faef"
    ):
        raise ValueError("expected the frozen mincho-v5 / GJ-2026-12-13.3 index")
    if meta["build_info"]["preset"] != "mincho-v5":
        raise ValueError("unexpected rendering preset")
    with (data / "index.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    assert len(rows) == 70204 and step == 256
    (out / "chunks").mkdir(parents=True, exist_ok=True)
    names = set()
    for start in range(0, len(rows), step):
        key = f"{start // step:03d}"
        details = json.loads((data / "details" / f"d{key}.json").read_text())
        chunk = rows[start : start + step]
        assert len(chunk) == len(details)
        for r, v in zip(chunk, details):
            uid = r["src"], r["gid"]
            assert uid not in names
            names.add(uid)
            deps = {x["name"]: x["kage"] for x in v["direct_refs"] if x["found"]}
            deps.update(v.get("nested_refs", {}))
            assert not v["missing_refs"]
            r.update(raw=v["raw_kage"] or "", deps=deps)
        (out / "chunks" / f"{key}.json").write_text(
            json.dumps(chunk, separators=(",", ":"))
        )


if __name__ == "__main__":
    extract(*map(Path, sys.argv[1:]))

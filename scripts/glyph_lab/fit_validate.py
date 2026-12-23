"""Publish a manifest only after checking the raster and all measurement frames."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
from fit_compact import COMPACT
from fit_roster import PIN, require
from pan_plan import digest, read, store


def verify(root, linked=False):
    layout = read(root / "layout.json")
    roster = read(root / "roster.json")
    check = read(root / "check.json")
    rows = roster["rows"]
    frames = {}
    compact = roster.get("profile") == "compact"
    require(compact == (layout.get("profile") == "compact"), "profile mismatch")
    pins = COMPACT if compact else PIN
    sizes = [16, 24, 32, 128] if compact else [24, 128]
    require(layout.get("dimensions", [24, 128]) == sizes, "wrong sizes")
    require(roster["fonts"] == pins and layout["files"] == list(pins), "unverified input")
    require(layout["wasm"] == digest(root / "fit.wasm"), "wrong wasm")
    require(layout["roster"] == digest(root / "roster.json"), "wrong roster")
    require(check["maskDigest"] == layout["maskDigest"], "raster mismatch")
    require(
        layout["comparisons"] == len(rows) * 13 * len(sizes) * len(layout["samples"]), "incomplete sample"
    )
    require(
        (len(rows), check["checked"]) == ((70769, 3679988) if compact else (75309, 1830522)),
        "incomplete scope",
    )
    require(
        check["sizes"] == sizes and check["weights"] == layout["samples"] == [400, 473, 300, 700],
        "wrong QA sample",
    )
    ids = np.array([r[:3] for r in rows])
    gj, d, k = (ids > 0).T
    common = d & k
    expect = np.column_stack([d, common, common, common, k, common, d, k, k, d, d, k, k])
    if compact:
        require(common.all() and np.array_equal(ids[:, 1], ids[:, 2]), "GID changed")
    for px in sizes:
        base = None
        for w in [400] + [i for i in range(300, 701) if i != 400]:
            key = f"{px}/{w}"
            blob = (root / "metrics" / (key + ".bin")).read_bytes()
            data = np.frombuffer(blob, "<u2").reshape(len(rows), 15)
            holes = data.view(np.uint8)[:, 26:30]
            require(np.array_equal(data[:, :13] != 65535, expect), f"invalid missing values {key}")
            require(np.array_equal(holes != 255, expect[:, 9:]), f"invalid counters {key}")
            if w == 400:
                base = data
                require(np.all(data[:, 6:9][expect[:, 6:9]] == 65534), f"400 mismatch {key}")
            else:
                require(np.array_equal(data[:, 9], base[:, 9]), f"reference area changed {key}")
                require(
                    np.array_equal(holes[:, 0], base.view(np.uint8)[:, 26]),
                    f"reference counters changed {key}",
                )
            if compact:
                # 32 and 128 ppem both have integral 26.6 units per FUnit.
                if w == 400 and px in (32, 128):
                    require(np.all(data[:, 0] == 65534), f"default outline mismatch {key}")
                frames[key] = hashlib.sha256(blob).hexdigest()
                continue
            shared = data[gj]
            require(
                np.array_equal(shared[:, [0, 4, 6, 10]], shared[:, [1, 5, 7, 11]])
                and np.all(shared[:, 3] == 65534)
                and np.array_equal(holes[gj, 1], holes[gj, 2]),
                f"GJ in v0.10 must match {key}",
            )
            frames[key] = hashlib.sha256(blob).hexdigest()
    store(
        root / "metrics.json",
        {
            "version": 1,
            "stride": 15,
            "layout": digest(root / "layout.json"),
            "frames": frames,
            "linked": linked,
        },
    )
    print(len(rows), "rows,", len(frames), "frames,", len(rows) * len(frames), "measurements")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--linked", action="store_true", help="Both compare/ and compact/ are available")
    verify(**vars(p.parse_args()))

"""Verify the edited contours produced with the optional transfer pen."""

from argparse import ArgumentParser
from pathlib import Path
import json

import pathops

from sources import ROOT, hash_of
from tip_site import bundle
from tip_contact_report import read, summarize
from tip_web import OUT


def report(root, page, out, replay):
    base = root / "nibs"
    folder = base / "transfer"
    release = hash_of(page)
    pen = read(folder / "pen.json")["sha"]
    assert bundle(page)[1]["transfer"]["sha"] == pen
    results = summarize(folder, "editor", "audit", release, replay, folder / "replay")
    for d in results["vector"]["faces"]:
        for name in ["audit", "replay"] if replay else ["audit"]:
            manifest = read(folder / name / (d["hand"] + ".json"))
            assert manifest["weights"] == pen and manifest["hand"] == d["hand"]
            assert manifest["policy"] == "editor" and manifest["n"] == d["n"]
    audit = dict(
        page=release,
        atlas=hash_of(base / "atlas.jsonl"),
        transfer=pen,
        method="change across area > 0.25, distinct contour pairs, at least one edited",
        units="1000 UPM",
        pathops=pathops.__version__,
        editor=results,
    )
    for kind, row in results.items():
        print(kind, *(row[k] for k in ("n", "attempts", "checked", "skipped", "affected")))
    out.write_text(json.dumps(audit, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-transfer-contacts.json"))
    p.add_argument(
        "--replay", action="store_true", help="match every arc against the final release"
    )
    report(**vars(p.parse_args()))

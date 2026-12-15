"""Verify the edited contours produced with the optional transfer pen."""

from argparse import ArgumentParser
from pathlib import Path
import json

import pathops

from sources import ROOT, hash_of
from tip_site import bundle
from tip_contact_report import read, summarize
from tip_web import OUT


def report(root, page, out, replay, practice=False):
    base = root / "nibs"
    mode = "practice" if practice else "transfer"
    folder = base / mode
    release = hash_of(page)
    pen = hash_of(folder / "sheet.json") if practice else read(folder / "pen.json")["sha"]
    data = bundle(page)[1]
    assert data[mode]["sha"] == pen
    results = summarize(
        folder,
        "editor",
        "audit",
        release,
        replay,
        folder / "replay",
        10049 if practice or "extra" in data else 6355,
    )
    for d in results["vector"]["faces"]:
        for name in ["audit", "replay"] if replay else ["audit"]:
            manifest = read(folder / name / (d["hand"] + ".json"))
            assert manifest["weights"] == pen and manifest["hand"] == d["hand"]
            assert manifest["policy"] == "editor" and manifest["n"] == d["n"]
    audit = dict(
        page=release,
        atlas=hash_of(base / "atlas.jsonl"),
        **{mode: pen},
        method="change across area > 0.25, distinct contour pairs, at least one edited",
        units="1000 UPM",
        pathops=pathops.__version__,
        editor=results,
    )
    if "extra" in data:
        audit["wideAtlas"] = hash_of(base / "wide/nibs/atlas.jsonl")
        assert audit["wideAtlas"] == data["extra"]["atlas"]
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
    p.add_argument("--practice", action="store_true")
    opts = p.parse_args()
    if opts.practice and opts.out.name == "nibs-transfer-contacts.json":
        opts.out = opts.out.with_name("nibs-practice-contacts.json")
    report(**vars(opts))

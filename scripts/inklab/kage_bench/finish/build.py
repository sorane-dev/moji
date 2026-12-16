"""Stage a KAGE-native shape pen under work/ without modifying any source checkout."""

import json
import shutil
import subprocess
from argparse import ArgumentParser
from pathlib import Path

from sources import hash_of

from ..build import HERE, mirror, validate
from ..probe import DEFAULT, DUMP, LAB
from .reference import HOME

SRC = HERE / "finish"
HAND = HERE / "weight"
EX = LAB / "target/release/examples"


def engine(dest):
    lib = dest / "crates/moji-kage-engine/src"
    target = lib / "finish"
    target.mkdir(exist_ok=True)
    for key in ("mod", "cut", "cues", "decode", "guard", "layout", "paper"):
        origin = SRC / (key + ".rs")
        if origin.exists():
            shutil.copyfile(origin, target / origin.name)
    with (lib / "lib.rs").open("a") as f:
        f.write("\npub mod finish;\n")


def stage(repo, targets, offline):
    dest = mirror(repo, "ends/core")
    engine(dest)
    folder = dest / "crates/moji-kage-cli/examples"
    folder.mkdir(exist_ok=True)
    if "bank" in targets:
        shutil.copyfile(
            folder.parent / "src" / "ai_catalog.rs", folder / "ai_catalog.rs"
        )
    for k in ("optical", "preserve"):
        shutil.copyfile(HAND / (k + ".rs"), folder / (k + ".rs"))
    cmd = [
        "cargo",
        "build",
        "-j2",
        "--release",
        "--target-dir",
        str((LAB / "target").resolve()),
        "-p",
        "moji-kage-cli",
    ]
    if offline:
        cmd.append("--offline")
    for key in targets:
        shutil.copyfile(SRC / (key + ".rs"), folder / (key + ".rs"))
        cmd += ["--example", key]
    subprocess.run(cmd, cwd=dest, check=True)
    validate(dest, repo)


def scan():
    from collections import Counter

    subprocess.run([EX / "scan", HOME, DUMP], check=True)
    raw = HOME / "raw_keys.json"
    keys = json.loads(raw.read_text())
    assert len(keys) == 10049
    (HOME / "keys.json").write_text(
        json.dumps({"sha": hash_of(raw), "hints": keys}, ensure_ascii=False)
    )
    print("attempts", Counter(row[1] for _, h in keys.values() for row in h))
    counts = {i: Counter() for i in (-1, 0, 1)}
    for c, seq in map(json.loads, (HOME / "source.jsonl").open()):
        for w, rows in seq:
            counts[w].update(r[1] for r in rows)
        if c in "永木心水":
            print(c, [(x[0], x[1], x[2][:5]) for x in seq[0][1]])
    print("captured", counts)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("programs", nargs="+")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--run", action="store_true")
    args = p.parse_args()
    stage(args.repo, args.programs, args.offline)
    if args.run:
        for item in args.programs:
            if item == "scan":
                scan()
            else:
                subprocess.run([EX / item, HOME, DUMP], check=True)

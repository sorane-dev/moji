"""Stage the native weight study under work/ at the audit pin."""

from argparse import ArgumentParser
import shutil
import subprocess
from pathlib import Path
from ..build import HERE, mirror, validate
from ..probe import DEFAULT, DUMP, LAB

SRC = HERE / "weight"
HOME = LAB / "response"
BIN = LAB / "target/release/examples"


def build(repo=DEFAULT, offline=False, jobs=("collect",)):
    dest = mirror(repo, "weight-source")
    folder = dest / "crates/moji-kage-cli/examples"
    folder.mkdir(exist_ok=True)
    for file in SRC.glob("*.rs"):
        shutil.copyfile(file, folder / file.name)
    cmd = [
        "cargo",
        "build",
        "--release",
        "-j2",
        "--target-dir",
        str((LAB / "target").resolve()),
        "-p",
        "moji-kage-cli",
    ]
    if offline:
        cmd.append("--offline")
    for job in jobs:
        cmd.extend(["--example", job])
    subprocess.run(cmd, cwd=dest, check=True)
    validate(dest, repo)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--run", action="store_true")
    p.add_argument("jobs", nargs="+")
    o = p.parse_args()
    build(o.repo, o.offline, o.jobs)
    if o.run:
        for name in o.jobs:
            subprocess.run([BIN / name, HOME, o.dump], check=True)


if __name__ == "__main__":
    main()

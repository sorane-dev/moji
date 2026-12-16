"""Run the same audit on real font files, retaining per-GID evidence locally."""

from argparse import ArgumentParser
import subprocess

from .probe import LAB, IPAMJ, ACGJM
from .twins import LABELS

BINS = LAB / "target/release/examples"
SCRIPTS = {"light": "light", "regular": "reg", "medium": "medium", "gothic": "sans"}
SUFFIXES = {"ttf": ".ttf", "cff": ".otf", "fine": ".fine.otf"}


def pair(label, group, mode):
    files = list((LAB / "paired-fonts" / label).glob(f"*-{group}.ttf"))
    if len(files) != 1:
        raise ValueError(f"expected one {group} in {label}, got {files}")
    return files[0].with_suffix(SUFFIXES[mode])


def run(label, mode, group):
    target = LAB / "gj" / f"{mode}-{SCRIPTS[label]}"
    if group == "MJ":
        subprocess.run(
            [
                BINS / "uvs",
                LAB / "regular/ivs_audit.tsv",
                IPAMJ,
                pair(label, group, mode),
                target.with_suffix(".tsv"),
            ],
            check=True,
        )
    else:
        subprocess.run(
            [BINS / "printed", LAB / "gj/audit.jsonl", ACGJM, pair(label, group, mode), target],
            check=True,
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs="+", choices=LABELS)
    parser.add_argument("--group", nargs="+", default=["GJ", "MJ"], choices=["GJ", "MJ"])
    parser.add_argument("--mode", nargs="+", default=list(SUFFIXES), choices=SUFFIXES)
    options = parser.parse_args()
    for label in options.labels:
        for group in options.group:
            for mode in options.mode:
                print(label, group, mode, flush=True)
                run(label, mode, group)

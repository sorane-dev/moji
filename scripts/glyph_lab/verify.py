"""Fail before training on a changed mask or a train/validation/test intersection."""

import argparse
import json
from pathlib import Path

from metrics import load
from prepare import split


def verify(root):
    assignments = {}
    for task in ("noto", "mj"):
        for part in ("train", "validation", "test"):
            path = root / task / part
            manifest = json.loads((path / "manifest.json").read_text())
            for view in manifest["masks"]:
                load(path, view)
            for row in manifest["rows"]:
                if split(row["radical"]) != part:
                    raise ValueError("incorrect primary radical split")
                for key in ("codepoint", "id", "source"):
                    if key not in row:
                        continue
                    if assignments.setdefault((key, row[key]), part) != part:
                        raise ValueError(f"split leakage: {row}")
    print("Verified disjoint splits and input hashes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    verify(parser.parse_args().data)

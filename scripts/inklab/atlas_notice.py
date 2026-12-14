"""Keep the font authors' notices with this curve model and proof exports."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from fontout import credits
from kana_data import files, PANEL
from sources import ROOT


def prepare(root):
    bank = root / "kana-atlas"
    with TemporaryDirectory() as tmp:
        location = Path(tmp)
        names = files(root)
        info = credits([names[key] for key in PANEL["train"]], location)
        all_text = []
        for path in sorted(location.glob("*-OFL.txt")):
            all_text.append(path.name.removesuffix("-OFL.txt") + "\n" + path.read_text())
        (bank / "Training-OFL.txt").write_text("\n\n".join(all_text), encoding="utf-8")
        (bank / "authors.json").write_text(
            json.dumps(dict(authors=info, items=len(all_text)), ensure_ascii=False) + "\n"
        )
        print("SIL OFL notices", len(all_text), "copyright text", len(info))


def copy(root, dest):
    bank = root / "kana-atlas"
    filename = "Training-OFL.txt"
    (dest / filename).write_bytes((bank / filename).read_bytes())
    return json.loads((bank / "authors.json").read_text())["authors"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    prepare(**vars(p.parse_args()))

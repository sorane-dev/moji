"""Publish only checked bundles, trace summaries, named networks and proofs.

Never copy per-glyph training data, worker caches, raw support outlines,
private imported fonts or the source-to-filename table.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import shutil

from sources import ROOT, hash_of
from tip_site import bundle
from .pack import MODULES, parameters


def assemble(src, destination):
    def load(file):
        return json.loads(file.read_text())

    sheet = src / "delta.html"
    report = src.parent / "press/craft/report.json"
    result = load(src / "results.json")
    replay = load(src / "replay.json")
    held = load(src / "visits-v2/report.json")
    study = bundle(sheet)[1]["craft"]
    assert held["plan"]["page"] == replay["page"] == hash_of(sheet)
    assert held["plan"]["craft_worker"] == study["parser"]
    assert held["plan"]["modules"]["craft"] == study["sha"] == result["pen"]
    assert hash_of(report) == result["report"] == replay["report"]
    assert load(src / "confirm.json")["report"] == replay["report"]
    assert len(replay["kit"]) == 4 and len(replay["faces"]) == 4
    for doc in replay["kit"].values():
        assert doc["kit"] == hash_of(src / "final.zip")
        assert not set(doc["counts"]).intersection(study["letters"])
    assert len(study["letters"]) == 64
    for doc in replay["faces"].values():
        assert doc["positions"] == 10049
    files = {
        "nibs.html": sheet,
        "nibs-craft.json": src / "results.json",
        "nibs-craft-proof.json": report,
        "nibs-craft-replay.json": src / "replay.json",
        "nibs-craft-contacts.json": src / "confirm.json",
        "nibs-craft-import.json": src / "visits-v2/report.json",
        "nibs-craft.zip": src / "final.zip",
        "nibs-craft.png": src / "final.png",
        "nibs-craft-gothic.png": src / "final-gothic.png",
    }
    for key, relative in MODULES.items():
        folder = src / relative
        _, model = parameters(folder)
        assert result["models"][key] == model
        for filename in ["model.safetensors", "log.json", "report.json"]:
            item = folder / filename
            if item.is_file():
                files[f"nibs-craft/{relative}/{filename}"] = item
    for name, source in files.items():
        if name.endswith((".json", ".html")):
            text = source.read_text()
            if "/home/" in text or "file:///" in text:
                raise ValueError(f"local path in {name}")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or hash_of(source) != hash_of(target):
            shutil.copyfile(source, target)
        assert hash_of(target) == hash_of(source)
        print(name, target.stat().st_size)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=ROOT / "nibs/craft")
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab"))
    options = p.parse_args()
    assemble(options.folder, options.out)

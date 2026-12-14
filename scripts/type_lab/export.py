"""Install an explicitly selected model and its cross-runtime test vector."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from prepare import EXE, HERE, LAB, ROOT, digest
from safetensors.numpy import load_file, save_file


def profiles_for_drafting(root, weights):
    observations = json.loads((root / "profiles.json").read_text())
    profiles = {}
    for file, expected in json.loads((HERE / "fonts.json").read_text()).items():
        font = root / "sources/fonts" / file
        if font.suffix not in (".ttf", ".ttc"):
            continue
        if digest(font) != expected:
            raise ValueError(f"unexpected version {font}")
        prior = observations[font.stem]
        command = [
            EXE,
            "sample",
            "--dict",
            root / "dictionary.json",
            "--font",
            font,
            "--model",
            weights,
        ]
        if prior["mincho"]:
            command.append("--mincho")
        profile = json.loads(subprocess.check_output(command))
        if {k: profile[k] for k in prior} != prior:
            raise ValueError(f"inconsistent measurements for {file}")
        profiles[font.stem] = profile
    if profiles.keys() != observations.keys():
        raise ValueError("inconsistent selection of fonts")
    return dict(sorted(profiles.items()))


def export(root, model, out):
    out.mkdir(exist_ok=True, parents=True)
    weights = "optics.safetensors"
    tensors = load_file(model / weights)
    tensors.update(
        {
            f"link.{key}": value
            for key, value in load_file(model / "links.safetensors").items()
        }
    )
    save_file(tensors, out / weights)
    (out / weights).chmod(0o644)
    profiles = profiles_for_drafting(root, out / weights)
    (out / "profiles.json").write_text(
        "{\n"
        + ",\n".join(f'  "{name}": {json.dumps(p)}' for name, p in profiles.items())
        + "\n}\n"
    )
    log = json.loads((model / "log.json").read_text())
    meta = dict(
        log["info"],
        sha256=sha256((out / weights).read_bytes()).hexdigest(),
        glyphwiki=(root / "dump.sha256").read_text().strip(),
        fonts=sha256((HERE / "fonts.json").read_bytes()).hexdigest(),
        links=json.loads((model / "links.json").read_text()),
        counts=json.loads((root / "split.json").read_text()),
        selection=min(log["log"], key=lambda item: item["score"]),
    )
    (out / "training.json").write_text(json.dumps(meta, indent=2) + "\n")
    # Strip padding. This fixture contains only inputs and expected outputs
    # from the training runtime, never a reference outline.
    row = json.loads((model / "example.json").read_text())
    n = sum(row.pop("mask"))
    row["x"] = row["x"][:n]
    row["local"] = row["local"][:n]
    row["rel"] = [v for r in row["rel"][:n] for v in r[:n]]
    (out / "parity.json").write_text(json.dumps(row, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--model", type=Path, default=LAB / "model")
    p.add_argument("--out", type=Path, default=ROOT / "presets/type-lab")
    args = p.parse_args()
    export(args.root, args.model, args.out)

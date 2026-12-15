"""Recover v6/v4 KAGE controls with the reference implementation."""

from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from sources import HERE, ROOT, hash_of
from tip_labels import LABELS

PIN = "b79155792c666567822c2a30da1aea3ca6d9a6d7"


def build_runner(out, source, runner):
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp).resolve()
        # Use an isolated Cargo project. Do not change any crate in the
        # source being evaluated or the developer's Cargo.lock.
        crates = source.resolve() / "crates"
        manifest = f"""[package]
name = "ink-lab-kage"
edition = "2024"
version = "0.0.1"
[workspace]
[dependencies]
moji-kage-engine = {{path={json.dumps(str(crates / "moji-kage-engine"))}}}
moji-kage-format = {{path={json.dumps(str(crates / "moji-kage-format"))}}}
serde_json = "1"
[[bin]]
name = "kage_ends"
path = {json.dumps(str(runner.resolve()))}
"""
        project = folder / "Cargo.toml"
        project.write_text(manifest)
        dest = out.resolve() / "bin"
        subprocess.run(
            [
                "cargo",
                "build",
                "--release",
                "--manifest-path",
                str(project),
                "--target-dir",
                str(dest),
                "-j3",
            ],
            check=True,
        )
    return dest / "release/kage_ends"


def collect(root, dump, source, labels=LABELS):
    out = root / "nibs"
    out.mkdir(parents=True, exist_ok=True)
    runner = HERE / "tip_kage.rs"
    (out / "ids.txt").write_text("".join(sorted(labels)))
    exe = build_runner(out, source, runner)
    shapes = out / "kage.jsonl"
    presets = [source / "presets" / (s + ".json") for s in ("mincho-v6", "gothic-v4")]
    deps = [dump, *presets, out / "ids.txt"]
    with shapes.open("wb") as f:
        subprocess.run([str(exe), *map(str, deps)], check=True, stdout=f)
    info = {p.name: hash_of(p) for p in [*deps, shapes]}
    info["revision"] = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    (out / "kage.json").write_text(json.dumps(info, indent=1) + "\n")
    print(shapes, info)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--dump", type=Path, default=Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
    )
    p.add_argument("--source", type=Path, default=Path("work/inklab-site"))
    a = p.parse_args()
    collect(a.root, a.dump, a.source)

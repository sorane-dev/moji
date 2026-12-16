"""Compile an isolated example against the original AI gate and native engine.

All Rust sources for the seven crates come from the same pinned commit. Native
IO, raster and boolean features are unified. No change to approval thresholds.
"""

from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess

from .build import mirror, validate, HERE
from .probe import LAB, DEFAULT


def prepare(repo):
    extra = ["crates/moji-kage-ai", "crates/moji-glyph-io"]
    dest = mirror(repo, "judge", extra)
    for folder in extra:
        file = dest / folder / "Cargo.toml"
        # Cargo 1.98, as in build.mirror(). These are the same features
        # the native CLI already enables in this process.
        text = file.read_text().replace(
            "workspace = true, default-features = false", "workspace = true"
        )
        file.write_text(text)
    lib = dest / "crates/moji-kage-font/src"
    shutil.copyfile(HERE / "font/cff.rs", lib / "cff_proof.rs")
    with (lib / "lib.rs").open("a") as f:
        f.write('\n#[cfg(feature="verify")] pub mod cff_proof;\n')
    cli = dest / "crates/moji-kage-cli"
    with (cli / "Cargo.toml").open("a") as f:
        f.write("""
moji-kage-ai = {workspace=true,features=["native"]}
moji-glyph-io = {workspace=true,features=["native-io"]}
""")
    (cli / "examples").mkdir(exist_ok=True)
    for f in sorted((HERE / "experiments").glob("*.rs")):
        shutil.copyfile(f, cli / "examples" / f.name)
    return dest


def build(repo, commands, offline):
    dest = prepare(repo)
    target = (LAB / "target").resolve()
    cmd = ["cargo", "build", "-j2", "--release", "--target-dir", str(target), "-p", "moji-kage-cli"]
    for name in commands:
        cmd.extend(["--example", name])
    if offline:
        cmd.append("--offline")
    subprocess.run(cmd, cwd=dest, check=True)
    validate(dest, repo)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--offline", action="store_true")
    p.add_argument("jobs", nargs="*")
    o = p.parse_args()
    build(o.repo, o.jobs, o.offline)

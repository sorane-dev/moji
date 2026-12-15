"""Build a minimal standalone outline reader for the browser hand picker."""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory

from sources import HERE, ROOT, hash_of

TARGET = "wasm32-unknown-unknown"
CHECKSUM = "d2df906b07856748fa3f6e0ad0cbaa047052d4a7dd609e231c4f72cee8c36f31"


def build(root):
    folder = (root / "nibs" / "type").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as place:
        base = Path(place)
        (base / "Cargo.toml").write_text("""[package]
name="tip_face"
version="0.0.1"
edition="2024"
[workspace]
[lib]
path="tip_face.rs"
crate-type=["cdylib"]
[dependencies]
ttf-parser={version="=0.25.1",default-features=false,features=["std","variable-fonts"]}
[profile.release]
opt-level="s"
panic="abort"
strip="symbols"
codegen-units=1
lto=true
""")
        (base / "Cargo.lock").write_text(f"""version = 4

[[package]]
name = "tip_face"
version = "0.0.1"
dependencies = [
 "ttf-parser",
]

[[package]]
name = "ttf-parser"
version = "0.25.1"
source = "registry+https://github.com/rust-lang/crates.io-index"
checksum = "{CHECKSUM}"
""")
        copyfile(HERE / "tip_face.rs", base / "tip_face.rs")

        def cargo(*args):
            return subprocess.check_output(["cargo", *args, "--locked"], cwd=base)

        target = folder / "target"
        cargo("build", "--target", TARGET, "--target-dir", target, "--release")
        meta = json.loads(cargo("metadata", "--format-version=1", "--filter-platform", TARGET))
        files = [v for v in meta["packages"] if v.get("source")]
        assert (
            len(files) == 1 and files[0]["name"] == "ttf-parser" and files[0]["version"] == "0.25.1"
        )
        home = Path(files[0]["manifest_path"]).parent
        copyfile(home / "LICENSE-MIT", folder / "LICENSE-MIT")
        out = folder / "tip_face.wasm"
        copyfile(target / TARGET / "release" / out.name, out)
        print(out.name, out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    build(p.parse_args().root)

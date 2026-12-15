"""Build the local KAGE reader used for glyphs outside the printed catalogue.

Only the engine and the presets at the pinned revision are used. The
training data, GlyphWiki dump, main checkout and workspace lock are not
required. The component graph is supplied at runtime by the designer.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory

from sources import HERE, ROOT, hash_of
from tip_kage import PIN

TARGET = "wasm32-unknown-unknown"


def build(root, source, press=False):
    source = source.resolve()
    revision = subprocess.check_output(
        ["git", "-C", source, "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != PIN:
        raise ValueError(f"expected isolated engine worktree at {PIN}")
    subprocess.run(
        [
            "git",
            "-C",
            source,
            "diff",
            "--quiet",
            "HEAD",
            "--",
            "crates/moji-kage-engine",
            "crates/moji-kage-format",
            "presets/mincho-v6.json",
            "presets/gothic-v4.json",
            "Cargo.toml",
        ],
        check=True,
    )
    folder = (root / "nibs" / ("press/port" if press else "port")).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "target"
    with TemporaryDirectory(dir=folder) as place:
        base = Path(place)

        def cargo(*args):
            return subprocess.check_output(["cargo", *args], cwd=base)

        crates = source / "crates"
        project = f"""[package]
name="tip_port"
version="0.0.1"
edition="2024"
[workspace]
[lib]
path="tip_port.rs"
crate-type=["cdylib"]
[dependencies]
moji-kage-format={{path={json.dumps(str(crates / "moji-kage-format"))},default-features=false}}
moji-kage-engine={{path={json.dumps(str(crates / "moji-kage-engine"))}}}
kurbo="0.13.1"
serde_json="1"
[profile.release]
panic="abort"
strip="symbols"
lto=true
codegen-units=1
opt-level="s"
"""
        (base / "Cargo.toml").write_text(project)
        copyfile(HERE / "tip_port.rs", base / "tip_port.rs")
        if press:
            with (base / "tip_port.rs").open("a") as code:
                code.write("\n" + (HERE / "tip_press_port.rs").read_text())
        lock = HERE / "tip-port.lock"
        copyfile(lock if lock.is_file() else source / "Cargo.lock", base / "Cargo.lock")
        for name in ("mincho-v6", "gothic-v4"):
            canonical = json.loads((source / "presets" / (name + ".json")).read_text())["params"]
            (base / (name + ".json")).write_text(json.dumps(canonical, separators=(",", ":")))
        args = ["--locked"] if lock.is_file() else []
        cargo("build", *args, "--release", "--target", TARGET, "--target-dir", target, "-j2")
        meta = json.loads(
            cargo("metadata", "--format-version=1", "--filter-platform", TARGET, "--locked")
        )
        output = folder / "tip_port.wasm"
        copyfile(target / TARGET / "release" / "tip_port.wasm", output)
        copyfile(base / "Cargo.lock", folder / "resolved.lock")
        entries = {}
        notices = [
            (
                "moji-kage-engine, moji-kage-format and the importer",
                (source / "LICENSE-MIT").read_text(),
            )
        ]
        for package in meta["packages"]:
            if not package.get("source"):
                continue
            directory = Path(package["manifest_path"]).parent
            name = package["name"] + "-" + package["version"]
            entries[name] = [
                package.get("license"),
                [
                    p.name
                    for p in directory.glob("*")
                    if p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))
                ],
            ]
            if "MIT" not in entries[name][0]:
                raise ValueError(f"review dependency license: {name}")
            for file in ("LICENSE-MIT", "LICENSE-UNICODE", "NOTICE"):
                if file == "LICENSE-MIT" or (directory / file).is_file():
                    notices.append((name + " " + file, (directory / file).read_text()))
        (folder / "notices.txt").write_text(
            "\n\n".join(title + "\n" + text.strip() for title, text in sorted(notices)) + "\n"
        )
        (folder / "registry.json").write_text(json.dumps(entries, indent=1) + "\n")
        print(output, output.stat().st_size, hash_of(output), len(entries))
        return output


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path("work/inklab-v6"))
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--press", action="store_true")
    a = p.parse_args()
    build(a.root, a.source, a.press)

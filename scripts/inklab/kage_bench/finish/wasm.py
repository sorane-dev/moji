"""Build the private interactive proof from the same zip as the CLI.

No checkout is patched. Only the KAGE parser and the two parts of the
original importer concerned with validation and bounded memory are reused.
"""

import json
import os
import subprocess
from argparse import ArgumentParser
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

from sources import hash_of

from ..probe import DEFAULT, GOTHIC, MINCHO
from .port import CHANGE, CLI, COMPAT, PATCH, PORT, SRC, ZIP, apply, clean

WEB = PORT / "wasm"
TARGET = "wasm32-unknown-unknown"
FILE = WEB / "terminal.wasm"
LOCK = SRC / "terminal.lock"


def reader():
    source = (SRC.parents[1] / "tip_port.rs").read_text()
    front = source[source.index("type Check") : source.index("fn guide")]
    validate = source[
        source.index("fn run(input") : source.index("    let mp: MinchoParams")
    ]
    validate = validate.replace(
        "fn run(input: &[u8]) -> Check<Value>",
        "fn load_source(input: &[u8]) -> Check<(String,MemoryGlyphStore)>",
    )
    tail = source[source.index("thread_local!") :]
    return front + validate + "    Ok((id,store))\n}\n" + tail


def notices(meta, repo):
    text = {
        "moji-kage-engine, moji-kage-format and the WebAssembly adapter": (
            repo / "LICENSE-MIT"
        ).read_text()
    }
    packages = {}
    missing = []
    for pkg in meta["packages"]:
        if not pkg.get("source"):
            continue
        key = pkg["name"] + "-" + pkg["version"]
        origin = Path(pkg["manifest_path"]).parent
        found = [
            p.name
            for p in sorted(origin.glob("*"))
            if p.is_file()
            and p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "LICENCE"))
        ]
        packages[key] = [pkg["license"], found]
        best = next(
            (
                n
                for n in [
                    "LICENSE-MIT",
                    "LICENSE-MIT.md",
                    "LICENSE",
                    "LICENSE.md",
                    "LICENSE.txt",
                    "LICENCE",
                ]
                if n in found
            ),
            None,
        )
        if best is None:
            missing.append((key, pkg["license"], found))
            continue
        for n in [
            best,
            *[
                k
                for k in found
                if k in ("LICENSE-UNICODE", "NOTICE", "COPYING.UNICODE") and k != best
            ],
        ]:
            text[key + " / " + n] = (origin / n).read_text()
    (WEB / "registry.json").write_text(json.dumps(packages, indent=1) + "\n")
    if missing:
        raise RuntimeError(missing)
    print("licences", {q[0] for q in packages.values()}, len(packages))
    (WEB / "notices.txt").write_text(
        "\n\n".join(k + "\n" + v.strip() for k, v in sorted(text.items())) + "\n"
    )


def build(repo, offline):
    WEB.mkdir(parents=True, exist_ok=True)
    target = (PORT.parent.parent / "target-finish-wasm").resolve()
    with clean(repo) as tree:
        with ZipFile(ZIP) as z:
            apply(tree, [z.read(name) for name in (COMPAT, PATCH, CHANGE)])
        pkg = tree / "terminal"
        pkg.mkdir()
        for item in (
            "optical.rs",
            "preserve.rs",
            "book.json",
            "wide.json",
            "ink-weights.json",
        ):
            copyfile(tree / CLI / item, pkg / item)
        for preset in (MINCHO, GOTHIC):
            raw = json.loads((repo / preset).read_text())["params"]
            (pkg / Path(preset).name).write_text(json.dumps(raw, separators=(",", ":")))
        (pkg / "reader.rs").write_text(reader())
        copyfile(SRC / "bridge.rs", pkg / "bridge.rs")
        (pkg / "Cargo.toml").write_text("""[package]
name="terminal"
version="0.1.0"
edition="2024"
[lib]
path="bridge.rs"
crate-type=["cdylib"]
[dependencies]
moji-kage-format={path="../crates/moji-kage-format",default-features=false}
moji-kage-engine={path="../crates/moji-kage-engine",default-features=false,features=["raster"]}
kurbo="0.13.1"
serde_json="1"
serde={version="1",features=["derive"]}
""")
        # A single workspace keeps local crate identities relative to its
        # root. Standalone path dependencies include the random temp name in
        # their crate ID, even after source locations have been remapped.
        if not LOCK.is_file():
            raise FileNotFoundError(LOCK)
        workspace = tree / "Cargo.toml"
        inherited = workspace.read_text().split("[workspace.package]", 1)[1]
        workspace.write_text(
            """[workspace]
resolver="3"
members=["terminal","crates/moji-kage-format","crates/moji-kage-engine"]
[profile.release]
panic="abort"
strip="symbols"
lto=true
codegen-units=1
opt-level="s"
[workspace.package]
"""
            + inherited
        )
        # The engine and parser have no native I/O or Boolean backend in
        # this web proof. Keep those optional packages out of its lockfile.
        for name in ("moji-kage-engine", "moji-kage-format"):
            manifest = tree / "crates" / name / "Cargo.toml"
            source = manifest.read_text().splitlines()
            minimal = []
            for line in source:
                key = line.split("=", 1)[0].strip()
                if key in {"tar", "flate2", "linesweeper"}:
                    continue
                if key in {"boolean-ops", "native-io", "default"}:
                    line = f"{key} = []"
                minimal.append(line)
            manifest.write_text("\n".join(minimal) + "\n")
        copyfile(LOCK, tree / "Cargo.lock")
        flags = ["--offline"] if offline else []
        if LOCK.is_file():
            flags.append("--locked")
        # WASM panic locations must never expose the checkout or cargo home.
        # Scrub only this build. Metadata below still needs the real paths.
        cargo_home = Path(
            os.environ.get("CARGO_HOME", Path.home() / ".cargo")
        ).resolve()
        aliases = [
            (tree.resolve(), "/moji"),
            (target, "/build"),
            (cargo_home, "/cargo"),
        ]
        options = [f"--remap-path-prefix={cargo_home}=/cargo"]
        subprocess.run(
            [
                "cargo",
                "build",
                "--release",
                "--target",
                TARGET,
                "--target-dir",
                target,
                "-j2",
                *flags,
            ],
            cwd=pkg,
            env={**os.environ, "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(options)},
            check=True,
        )
        copyfile(tree / "Cargo.lock", WEB / "resolved.lock")
        meta = json.loads(
            subprocess.check_output(
                [
                    "cargo",
                    "metadata",
                    "--locked",
                    "--offline",
                    "--format-version=1",
                    "--filter-platform",
                    TARGET,
                ],
                cwd=pkg,
            )
        )
        notices(meta, repo)
        built = target / TARGET / "release/terminal.wasm"
        content = built.read_bytes()
        if (
            any(os.fsencode(path) in content for path, _ in aliases)
            or os.fsencode(Path.home()) in content
        ):
            raise RuntimeError("non-portable local path in the web build")
        copyfile(built, FILE)
        info = {
            "wasm": hash_of(FILE),
            "bytes": FILE.stat().st_size,
            "archive": hash_of(ZIP),
            "lock": hash_of(WEB / "resolved.lock"),
        }
        (WEB / "provenance.json").write_text(json.dumps(info, indent=1) + "\n")
        print(FILE, info)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--offline", action="store_true")
    o = p.parse_args()
    build(DEFAULT, o.offline)

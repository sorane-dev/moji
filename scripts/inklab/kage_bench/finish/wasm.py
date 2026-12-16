"""Build the private interactive proof from the same zip as the CLI.

No checkout is patched. Only the KAGE parser and the two parts of the
original importer concerned with validation and bounded memory are reused.
"""

import json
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
[workspace]
[lib]
path="bridge.rs"
crate-type=["cdylib"]
[dependencies]
moji-kage-format={path="../crates/moji-kage-format",default-features=false}
moji-kage-engine={path="../crates/moji-kage-engine",default-features=false,features=["raster"]}
kurbo="0.13.1"
serde_json="1"
serde={version="1",features=["derive"]}
[profile.release]
panic="abort"
strip="symbols"
lto=true
codegen-units=1
opt-level="s"
""")
        copyfile(LOCK if LOCK.is_file() else tree / "Cargo.lock", pkg / "Cargo.lock")
        flags = ["--offline"] if offline else []
        if LOCK.is_file():
            flags.append("--locked")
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
            check=True,
        )
        copyfile(pkg / "Cargo.lock", WEB / "resolved.lock")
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
        copyfile(target / TARGET / "release/terminal.wasm", FILE)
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

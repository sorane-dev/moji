"""Build the exact production CLI and a separate read-only diagnostic example.

Cargo 1.98 rejects the root's inherited default-features conflict. Use only
the five native CLI crates and the same enabled native features. Never edit
the source checkout, its lockfile, the catalog, or the deployed presets.
"""

from argparse import ArgumentParser
from pathlib import Path
import io
import subprocess
import tarfile
import shutil
import tomllib

from .probe import LAB, DEFAULT, PIN

HERE = Path(__file__).resolve().parent
CRATES = ["cli", "engine", "format", "font", "eval"]


def mirror(repo, location="native", extra=()):
    files = [
        "Cargo.toml",
        "Cargo.lock",
        "site/public/fit-gap/index.html",
        *["crates/moji-kage-" + q for q in CRATES],
        *extra,
    ]
    branch = subprocess.check_output(["git", "-C", str(repo), "archive", PIN, *files])
    dest = LAB / location
    dest.mkdir(exist_ok=True, parents=True)
    with tarfile.open(fileobj=io.BytesIO(branch)) as source:
        source.extractall(dest, filter="data")
    root = dest / "Cargo.toml"
    text = root.read_text()
    head = '[workspace]\nresolver = "3"\nmembers = ["crates/*"]\n'
    if any(str(q).startswith("crates/moji-kage-editor/") for q in extra):
        head += 'exclude = ["crates/moji-kage-editor"]\n'
        head = head.replace('"crates/*"', ", ".join('"crates/moji-kage-' + c + '"' for c in CRATES))
    root.write_text(head + text[text.index("[workspace.package]") :])
    file = dest / "crates/moji-kage-engine/Cargo.toml"
    before = "moji-kage-format = { workspace = true, default-features = false }"
    assert file.read_text().count(before) == 1
    file.write_text(file.read_text().replace(before, "moji-kage-format.workspace = true"))
    return dest


def build(repo, targets, offline=False, workers=2):
    dest = mirror(repo)
    src = dest / "crates/moji-kage-cli/examples"
    src.mkdir(exist_ok=True)
    for path in HERE.glob("*.rs"):
        shutil.copyfile(path, src / path.name)
    args = ["cargo", "build", "--release", "-p", "moji-kage-cli", "-j", str(workers)]
    if offline:
        args.append("--offline")
    for name in targets:
        args.extend(["--bin", "moji-kage"] if name == "cli" else ["--example", name])
    target = (LAB / "target").resolve()
    subprocess.run([*args, "--target-dir", target], cwd=dest, check=True)
    validate(dest, repo)
    print(target / "release")


def validate(dest, repo):
    def lock(path):
        return {
            (q["name"], q["version"], q["checksum"])
            for q in tomllib.loads(path.read_text())["package"]
            if "checksum" in q
        }

    assert lock(dest / "Cargo.lock") <= lock(repo / "Cargo.lock")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--offline", action="store_true")
    p.add_argument("-j", type=int, default=2)
    p.add_argument("targets", nargs="+")
    o = p.parse_args()
    build(o.repo, o.targets, o.offline, o.j)

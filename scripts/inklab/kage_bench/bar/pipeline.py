"""Reproduce the frozen bar experiment and all generated-font checks.

Run at the root of the ink-lab worktree. The other worktree contains the
Rust code. FRHOME must be an independent output directory ending in /frame.
No downloads or writes to GlyphWiki, site trees or installed fonts.
"""

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import BASE, FACES, HOME, read, require
from .survey import ARCHIVES, VOLUMES

PHASES = (
    "compile",
    "baseline",
    "inventory",
    "trial",
    "select",
    "rebuild",
    "proof",
    "browsers",
    "exhibit",
    "constant-audit",
    "constant-plans",
    "constant-fonts",
    "constant-check",
    "constant-exhibit",
)
ROOT = BASE.resolve()
B = HOME.resolve()
M = "kage_bench.bar."


def execute(repo, dump, start, end, show):
    repo = repo.resolve()
    dump = dump.resolve()
    env = dict(os.environ)
    env["FRHOME"] = str(ROOT / "frame")
    env["PYTHONPATH"] = os.pathsep.join(
        (
            str(repo / "scripts"),
            str(Path(__file__).resolve().parents[2]),
            env.get("PYTHONPATH", ""),
        )
    )
    require(
        Path(os.environ["FRHOME"]).resolve().name == "frame"
        and ROOT != repo
        and ROOT != Path.cwd(),
        "choose a separate output/frame",
    )
    require(PHASES.index(start) <= PHASES.index(end), "nothing to do")

    def run(*parts, here=None, stdout=None, extra=None):
        cmd = list(map(str, parts))
        print("+", shlex.join(cmd), flush=True)
        if show:
            return
        options = {"cwd": here, "env": env | (extra or {})}
        if stdout:
            with stdout.open("wb") as f:
                subprocess.run(cmd, check=True, stdout=f, **options)
        else:
            subprocess.run(cmd, check=True, **options)

    def copy(src, dest):
        print("+ copy", src, dest, flush=True)
        if not show:
            shutil.copy2(src, dest)

    def folder(path):
        if not show:
            path.mkdir(exist_ok=True, parents=True)

    def module(name, *args):
        run(sys.executable, "-m", M + name, *args)

    cli = B / "proof"
    cat = repo / "crates/moji-kage-editor/public/gj-catalog.json"
    patches = repo / "data/public-kage-patches.json"
    args = [
        "--dump",
        dump,
        "--ipamj",
        ARCHIVES["MJ"].resolve(),
        "--acgjm",
        ARCHIVES["GJ"].resolve(),
        "--ai-catalog",
        cat,
        "--overlay-kage",
        patches,
    ]
    params = repo / "presets/mincho-v6.json"

    def compile_tools():
        target = ROOT / "targets/bar"
        extra = {"CARGO_TARGET_DIR": str(target)}
        run(
            "cargo",
            "build",
            "--release",
            "--locked",
            "-p",
            "moji-kage-cli",
            "--features",
            "definition-review,terminal-trace",
            "--bin",
            "moji-kage",
            "--example",
            "bar_survey",
            "--example",
            "bar_masks",
            here=repo,
            extra=extra,
        )
        copy(target / "release/moji-kage", cli)
        copy(target / "release/examples/bar_survey", B / "survey")
        copy(target / "release/examples/bar_masks", B / "masks")
        for key, dest in (
            ("white-probe", ROOT / "white/pass"),
            ("open-bar", B / "open"),
        ):
            folder(dest.parent)
            where = repo / "experiments" / key
            custom = {
                "CARGO_TARGET_DIR": str(ROOT / "targets" / key),
                "RUSTFLAGS": f"--remap-path-prefix={repo}=. --remap-path-prefix={Path.home()}/.cargo=/cargo --remap-path-prefix={Path.home()}/.rustup=/rustup --remap-path-prefix={Path.home()}=/local",
            }
            run(
                "cargo",
                "build",
                "--release",
                "--locked",
                "--bin",
                "moji-" + key,
                here=where,
                extra=custom,
            )
            rel = ROOT / "targets" / key / "release"
            copy(rel / ("moji-" + key), dest)
            if key == "open-bar":
                wasm = "wasm32-unknown-unknown"
                run(
                    "cargo",
                    "build",
                    "--release",
                    "--locked",
                    "--lib",
                    "--target",
                    wasm,
                    here=where,
                    extra=custom,
                )
                run(
                    "cargo",
                    "metadata",
                    "--locked",
                    "--format-version",
                    "1",
                    "--filter-platform",
                    wasm,
                    here=where,
                    extra=custom,
                    stdout=B / "meta.json",
                )
                copy(
                    ROOT / "targets" / key / wasm / "release/moji_open_bar.wasm",
                    B / "open.wasm",
                )

    def build(face, variant):
        changed = variant in ("trial", "selected", "hints")
        conditioned = variant in ("selected", "hints", "constant", "constant-hints")
        fixed = variant == "fixed" or variant.startswith("constant")
        hinted = variant in ("hints", "control", "constant-hints")
        design = [] if face == "Regular" else ["--weight", face.lower()]
        if changed or fixed:
            design += ["--finish", "book-bar-fixed" if fixed else "book-bar"]
        if conditioned:
            design += [
                "--finish-plan",
                B / ("constant" if fixed else "plans") / (face + ".json"),
            ]
        name = (
            "book-bar-fixed"
            if fixed
            else {
                "base": "current" if face == "Regular" else face.lower(),
                "control": "control",
            }.get(variant, "book-bar")
        )
        if face != "Regular" and variant != "base":
            name += "-" + face.lower()
        if variant in ("base", "trial", "constant-audit"):
            audit = ROOT / "audit/next" / name
            folder(audit)
            run(
                cli,
                "quality-audit",
                *args,
                "--mincho-params",
                params,
                "--gothic-params",
                repo / "presets/gothic-v4.json",
                "--by-glyph",
                "--out-dir",
                audit,
                *design,
                here=repo,
            )
        if variant == "constant-audit":
            return
        tag = (
            "next"
            if variant == "base"
            else "bar"
            if variant in ("fixed", "trial")
            else "bar-" + variant
        )
        path = ROOT / "fonts" / tag
        folder(path)
        for fmt in ("ttf", "otf"):
            hints = ["--cff-hinting", "none"]
            if hinted:
                hints = (
                    ["--tt-hinting", "stem-grid"]
                    if fmt == "ttf"
                    else ["--cff-hinting", "auto"]
                )
            run(
                cli,
                "build-font",
                *args,
                "--params",
                params,
                "--style",
                "mincho",
                "--set",
                "all",
                "--verify",
                "true",
                "--format",
                fmt,
                *hints,
                "--out",
                path,
                "--manifest",
                path / f"{name}-{fmt}.json",
                *design,
                here=repo,
            )

    def inventory():
        module("survey", "prepare")
        for _, s in VOLUMES.values():
            run(
                B / "survey",
                dump,
                B / f"names{s}.txt",
                cat,
                patches,
                B / f"samples{s}.jsonl",
                here=repo,
            )
        module("survey", "verify", "--repo", repo, "--bundled")
        if not show:
            table = read(B / "inventory.json")
            names = [n for v in table["volumes"].values() for n in v["cases"]]
            (B / "study.txt").write_text("\n".join(names) + "\n")
        run(
            B / "survey",
            dump,
            B / "study.txt",
            cat,
            patches,
            B / "drafts.jsonl",
            "--sources",
            here=repo,
        )

    folder(B)
    for index in range(PHASES.index(start), PHASES.index(end) + 1):
        stage = PHASES[index]
        print("==", stage, flush=True)
        if stage == "compile":
            compile_tools()
        elif stage == "baseline":
            for face in FACES:
                build(face, "base")
        elif stage == "inventory":
            inventory()
        elif stage == "trial":
            for face in FACES:
                build(face, "fixed")
                build(face, "trial")
        elif stage == "select":
            for face in FACES:
                for fmt in ("ttf", "otf"):
                    module("proof", face, fmt)
                module("microscope", face)
                module("paper", face, "--full")
            module("route")
        elif stage == "rebuild":
            for face in FACES:
                for option in ("selected", "control", "hints"):
                    build(face, option)
        elif stage == "proof":
            for face in FACES:
                module("certify", face, "freetype")
        elif stage == "browsers":
            for face in FACES:
                for engine in ("chromium", "firefox", "webkit"):
                    module("certify", face, engine)
        elif stage == "exhibit":
            module("show", repo, dump)
            for engine in ("chromium", "firefox", "webkit"):
                module("test_show", repo, "--browser", engine)
            module("plate")
        elif stage == "constant-audit":
            for face in FACES:
                build(face, "constant-audit")
        elif stage == "constant-plans":
            module("comparison", "plans")
        elif stage == "constant-fonts":
            for face in FACES:
                build(face, "constant")
                build(face, "constant-hints")
        elif stage == "constant-check":
            for face in FACES:
                for engine in ("freetype", "chromium", "firefox", "webkit"):
                    module("certify", face, engine, "--constant")
            module("comparison", "proofs")
        elif stage == "constant-exhibit":
            module("threshold")
            module("show", repo, dump, "--paired")
            for engine in ("chromium", "firefox", "webkit"):
                module("test_show", repo, "--paired", "--browser", engine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("dump", type=Path)
    parser.add_argument("--start", choices=PHASES, default=PHASES[0])
    parser.add_argument("--end", choices=PHASES, default=PHASES[-1])
    parser.add_argument("--dry-run", action="store_true")
    a = parser.parse_args()
    execute(a.repo, a.dump, a.start, a.end, a.dry_run)

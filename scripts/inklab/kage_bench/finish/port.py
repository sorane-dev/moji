"""Apply the two prior patches to a clean work tree and add --finish.

The terminal changes are a separate git diff. Compile and test only by
unpacking the distribution into an independent archive of the pinned commit.
"""

import io
import json
import os
import shutil
import subprocess
import tarfile
from argparse import ArgumentParser
from contextlib import contextmanager
from difflib import unified_diff
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from sources import hash_of

from ..build import validate
from ..probe import DEFAULT, LAB, OVERLAY, PIN
from ..weight.cli import patch
from ..weight.port import CLI, COMPAT, PATCH
from .build import SRC, engine
from .reference import HOME

PORT = Path(os.environ.get("INKLAB_FINISH_PORT", HOME / "port"))
BINARY = PORT / "moji-kage"
ROOT = Path("presets/ink-lab")
ZIP = PORT / "kage-finish.zip"
ENGINE = "crates/moji-kage-engine/src/"
CHANGE = "finish.patch"
BASE_PATCH = ROOT / "kage-build.zip"
EXISTING = [
    ENGINE + "lib.rs",
    CLI + "main.rs",
    CLI + "build_font.rs",
    CLI + "option.rs",
]
ADDED = [
    ENGINE + "finish/" + f + ".rs"
    for f in ("mod", "cues", "cut", "decode", "layout", "guard", "paper")
] + [CLI + "command.rs", CLI + "book.json", CLI + "wide.json"]


@contextmanager
def clean(repo):
    with TemporaryDirectory(dir=HOME.resolve()) as temp:
        p = Path(temp)
        raw = subprocess.check_output(
            [
                "git",
                "-C",
                str(repo),
                "archive",
                PIN,
                "Cargo.toml",
                "Cargo.lock",
                "crates",
                OVERLAY,
                "site/public/fit-gap/index.html",
            ]
        )
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            archive.extractall(p, filter="data")
        yield p


def apply(tree, values):
    # Patch 3 modifies files introduced by patch 2. Apply sequentially.
    for body in values:
        subprocess.run(
            ["git", "apply", "--no-index", "--whitespace=error", "-"],
            cwd=tree,
            input=body,
            env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tree.parent)},
            check=True,
        )


def install(tree):
    engine(tree)
    for file in ("book.json", "wide.json"):
        shutil.copyfile(HOME / file, tree / CLI / file)
    shutil.copyfile(SRC / "command.rs", tree / CLI / "command.rs")
    patch(tree / CLI / "main.rs", [("mod option;", "mod option;\nmod command;")])
    patch(
        tree / CLI / "option.rs",
        [
            (
                "pub struct OpticalArgs {",
                """pub struct OpticalArgs {
    /// Optional Mincho terminal pen. Wide is Regular only.
    #[arg(long,value_enum,default_value_t=crate::command::Finish::Original)]
    pub finish: crate::command::Finish,""",
            ),
            (
                "    model: Option<Pen>,",
                """    model: Option<Pen>,
    pub(super) terminal: Option<moji_kage_engine::finish::Pen>,""",
            ),
            (
                "Ok(Self { args, model })",
                """let terminal=args.finish.load(args.weight,gothic)?;
        Ok(Self { args, model,terminal })""",
            ),
            (
                "let net = self.model.as_ref()?;",
                """let Some(net) = self.model.as_ref() else{
            return self.regular_finish(strokes,p)
        };""",
            ),
            (
                """return Some(optical::assembled(
                &crate::preserve::balanced(&a, p, &shifts, which).0,
            ));""",
                """let mut layers=crate::preserve::balanced(&a, p, &shifts, which).0;
            self.finish_strokes(&a,&mut layers);
            return Some(optical::assembled(&layers));""",
            ),
            (
                "        let layers = if self.args.response",
                "        let mut layers = if self.args.response",
            ),
            (
                "        Some(optical::assembled(&layers))",
                "        self.finish_strokes(&a,&mut layers);\n        Some(optical::assembled(&layers))",
            ),
            (
                "            response: Method::Balanced,",
                """            response: Method::Balanced,
            finish: crate::command::Finish::Original,""",
            ),
            (
                "Mincho only. Regular follows the stock renderer and needs no model.",
                "Mincho only. With Original, Regular follows the stock renderer.",
            ),
        ],
    )
    patch(
        tree / CLI / "build_font.rs",
        [
            (
                "    let (subfamily, weight_class) = render_cfg.optical.name();",
                """    let (family_en,family_ja)=if let Some(label)=render_cfg.optical.args.finish.label(){
        (format!("{family_en} {label}"),family_ja.map(|s|format!("{s} {label}")))
    }else{(family_en,family_ja)};
    let (subfamily, weight_class) = render_cfg.optical.name();""",
            ),
            (
                "                // Volume 1: MJ",
                """                let prefix=if let Some(label)=args.optical.finish.label(){
                    format!("{prefix}-{label}")
                }else{prefix};

                // Volume 1: MJ""",
            ),
            (
                """            args.out.join(match args.optical.weight {
                crate::option::Weight::Regular => "manifest.json",
                crate::option::Weight::Light => "manifest-Light.json",
                crate::option::Weight::Medium => "manifest-Medium.json",
            })""",
                """            let base=match args.optical.weight {
                crate::option::Weight::Regular => "manifest",
                crate::option::Weight::Light => "manifest-Light",
                crate::option::Weight::Medium => "manifest-Medium",
            };
            let suffix=args.optical.finish.label().map(|s|format!("-{s}")).unwrap_or_default();
            args.out.join(format!("{base}{suffix}.json"))""",
            ),
        ],
    )
    subprocess.run(
        [
            "rustfmt",
            "--edition",
            "2024",
            "--config",
            "skip_children=true",
            *[p for p in EXISTING + ADDED if p.endswith(".rs")],
        ],
        cwd=tree,
        check=True,
    )


def build_diff(tree):
    original = {p: (tree / p).read_text().splitlines(True) for p in EXISTING}
    install(tree)
    edits = []
    for p in sorted(EXISTING + ADDED):
        edits.append(f"diff --git a/{p} b/{p}\n")
        if p in ADDED:
            edits.append("new file mode 100644\n")
        after = (tree / p).read_text().splitlines(True)
        assert after[-1].endswith("\n")
        delta = list(
            unified_diff(
                original.get(p, []),
                after,
                "a/" + p if p in original else "/dev/null",
                "b/" + p,
            )
        )
        assert delta, p
        edits.extend(delta)
    text = "".join(edits)
    assert "/home/" not in text
    file = PORT / CHANGE
    file.write_text(text)
    return file


def package(repo):
    PORT.mkdir(exist_ok=True, parents=True)
    with ZipFile(BASE_PATCH) as z:
        raw = {name: z.read(name) for name in (COMPAT, PATCH)}
    with clean(repo) as tree:
        apply(tree, raw.values())
        file = build_diff(tree)
        checks = {p: hash_of(tree / p) for p in EXISTING + ADDED}
    raw[CHANGE] = file.read_bytes()
    guide = f"""KAGE の筆端を生成する試作
対象は sorane-dev/moji の {PIN}。カタログの更新は含みません。
この ZIP には kage-build.zip の差分2本も同梱しています。実験用の作業ツリーで、順に適用してください。

git apply cargo-1.98.patch
git apply build-font.patch
git apply --check finish.patch
git apply finish.patch
cargo test --locked -p moji-kage-engine --lib --features raster
cargo test --locked -p moji-kage-cli --bin moji-kage
cargo test --locked -p moji-kage-font --features verify-raster --lib
cargo build --locked --release -p moji-kage-cli --bin moji-kage
target/release/moji-kage build-font --help

Cargo 1.98.1 の feature 継承を直す差分は最初の一つです。修正済みなら省略できます。
既存の build-font 引数に --finish book または --finish wide を追加します。
book は --weight light / regular / medium、wide は regular で使えます。明朝専用です。
--finish original または省略で従来の輪郭を使います。--weight の既定は regular です。
--otf で同じ輪郭からヒントなしの CFF1 も書きます。--set all では Book / Wide がファイル名に付きます。
単巻では --out に別々の .ttf を指定してください。生成した筆端は KAGE 原稿には保存されません。
検証条件と限界、手本の書体、権利表示
https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-finish.md
finish.patch SHA-256　{hash_of(file)}
"""
    raw["README.txt"] = guide.encode()
    with ZipFile(ZIP, "w") as z:
        for name, content in raw.items():
            h = ZipInfo(name)
            h.external_attr = 0o100644 << 16
            z.writestr(h, content, compress_type=ZIP_DEFLATED, compresslevel=9)
    print("kit", hash_of(ZIP), hash_of(file), ZIP.stat().st_size)
    (PORT / "entries.json").write_text(json.dumps(checks, indent=1) + "\n")


def exercise(repo, offline):
    with clean(repo) as tree:
        with ZipFile(ZIP) as z:
            apply(tree, [z.read(name) for name in (COMPAT, PATCH, CHANGE)])
        for path, digest in json.loads((PORT / "entries.json").read_text()).items():
            assert hash_of(tree / path) == digest, path
        flags = [
            "--locked",
            "--release",
            "-j2",
            "--target-dir",
            str((LAB / "target-port").resolve()),
        ]
        if offline:
            flags.append("--offline")
        cli = ["-p", "moji-kage-cli", "--bin", "moji-kage"]
        for action in (
            ["test", "-p", "moji-kage-engine", "--lib", "--features", "raster"],
            ["test", *cli],
            ["test", "-p", "moji-kage-font", "--features", "verify-raster", "--lib"],
            ["build", *cli],
        ):
            subprocess.run(["cargo", *action, *flags], cwd=tree, check=True)
        validate(tree, repo)
        assert hash_of(tree / "Cargo.lock") == hash_of(repo / "Cargo.lock")
        tmp = BINARY.with_suffix(".pending")
        shutil.copy2(LAB / "target-port/release/moji-kage", tmp)
        tmp.replace(BINARY)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--test", action="store_true")
    p.add_argument("--offline", action="store_true")
    o = p.parse_args()
    package(o.repo)
    if o.test:
        exercise(o.repo, o.offline)

"""Produce an opt-in build-font patch against the measured revision.

The laboratory keeps the historical tracking names for its comparisons.
For installation the proposed patch adds legacy and typographic family
names and avoids reusing the Regular output path with --set all.
"""

from argparse import ArgumentParser
from difflib import unified_diff
from pathlib import Path
import os
import io
import re
import tarfile
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from sources import hash_of
from ..probe import DEFAULT, LAB, OVERLAY, PIN
from ..build import validate
from .build import HOME
from .cli import PRESET, prepare, patch

BASE = "crates/moji-kage-"
CLI = BASE + "cli/src/"
LIB = BASE + "font/src/"
EXISTING = (CLI + "build_font.rs", CLI + "main.rs", LIB + "lib.rs", LIB + "builder.rs")
ADDITIONS = (
    CLI + "optical.rs",
    CLI + "option.rs",
    CLI + "preserve.rs",
    CLI + "ink-weights.json",
    LIB + "cff_proof.rs",
)
PATCH = "build-font.patch"
COMPAT = "cargo-1.98.patch"
PORT = HOME / "port"
BINARY = PORT / "moji-kage"


def enhance(dest):
    # Preserve byte identity for Regular. Other upright weights are mapped
    # to four-style families and to a single ID 16 extended family.
    patch(
        dest / (LIB + "builder.rs"),
        [
            (
                "    let mut name_records = vec![",
                """    let extended = matches!(
        (options.weight_class,options.style_name.as_str()),
        (300,"Light") | (500,"Medium")
    );
    let legacy_family = if extended { &full_name } else { &options.family_name };
    let legacy_style = if extended { "Regular" } else { options.style_name.as_str() };
    let mut name_records = vec![""",
            ),
            ("options.family_name.clone().into(),", "legacy_family.clone().into(),"),
            ("options.style_name.clone().into(),", "legacy_style.to_string().into(),"),
            (
                "    if let Some(ref fam_ja) = options.family_name_ja {",
                """    if extended {
        name_records.extend([
            NameRecord::new(3,1,0x0409,NameId::TYPOGRAPHIC_FAMILY_NAME,options.family_name.clone().into()),
            NameRecord::new(3,1,0x0409,NameId::TYPOGRAPHIC_SUBFAMILY_NAME,options.style_name.clone().into()),
        ]);
    }
    if let Some(ref fam_ja) = options.family_name_ja {""",
            ),
            (
                '        let full_ja = format!("{fam_ja} {sub_ja}");',
                """        let full_ja = format!("{fam_ja} {sub_ja}");
        if extended {
            name_records.extend([
                NameRecord::new(3,1,0x0411,NameId::TYPOGRAPHIC_FAMILY_NAME,fam_ja.to_owned().into()),
                NameRecord::new(3,1,0x0411,NameId::TYPOGRAPHIC_SUBFAMILY_NAME,sub_ja.to_owned().into()),
            ]);
        }
        let fam_ja = if extended { &full_ja } else { fam_ja };
        let sub_ja = if extended { "Regular" } else { sub_ja };""",
            ),
        ],
    )
    patch(
        dest / (CLI + "build_font.rs"),
        [
            (
                "                // Volume 1: MJ",
                """                let prefix = match args.optical.weight {
                    crate::option::Weight::Regular => prefix.to_owned(),
                    crate::option::Weight::Light => format!("{prefix}-Light"),
                    crate::option::Weight::Medium => format!("{prefix}-Medium"),
                };

                // Volume 1: MJ""",
            ),
            (
                'args.out.join("manifest.json")',
                """args.out.join(match args.optical.weight {
                crate::option::Weight::Regular => "manifest.json",
                crate::option::Weight::Light => "manifest-Light.json",
                crate::option::Weight::Medium => "manifest-Medium.json",
            })""",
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
            *[p for p in EXISTING + ADDITIONS if p.endswith(".rs")],
        ],
        cwd=dest,
        check=True,
    )


def compatibility(repo):
    # The pinned workspace declares two inherited dependencies with default
    # features on, then tries to turn them off in some members under Edition
    # 2024. Move the same choice to each member. This fix is separate from
    # the renderer so downstreams can ignore it after updating Cargo.toml.
    def change(m):
        name, body = m.groups()
        if "default-features" in body:
            return m[0]
        if body == ".workspace = true":
            return name + " = { workspace = true, default-features = true }"
        return name + body.replace(
            "workspace = true", "workspace = true, default-features = true"
        ).replace('" }', '", default-features = false }')

    changes = []
    command = ["git", "-C", str(repo)]
    files = subprocess.check_output(
        [*command, "ls-tree", "-r", "--name-only", PIN, "Cargo.toml", "crates"]
    ).decode()
    for path in files.splitlines():
        if not re.fullmatch(r"(crates/[^/]+/)?Cargo\.toml", path):
            continue
        before = subprocess.check_output([*command, "show", f"{PIN}:{path}"]).decode()
        after = re.sub(r"^(moji-kage-(?:format|engine))(.+)$", change, before, flags=re.M)
        if before != after:
            changes.append(f"diff --git a/{path} b/{path}\n")
            changes.extend(
                unified_diff(
                    before.splitlines(True), after.splitlines(True), "a/" + path, "b/" + path
                )
            )
    assert sum(line.startswith("diff --git") for line in changes) == 7
    path = PORT / COMPAT
    path.write_text("".join(changes))
    return path


def render(repo, model):
    dest = prepare(repo, model, portable=True)
    enhance(dest)
    changes = []
    for p in sorted(EXISTING + ADDITIONS):
        original = []
        changes.append(f"diff --git a/{p} b/{p}\n")
        if p in ADDITIONS:
            changes.append("new file mode 100644\n")
        else:
            original = (
                subprocess.check_output(["git", "-C", str(repo), "show", f"{PIN}:{p}"])
                .decode()
                .splitlines(True)
            )
        updated = (dest / p).read_text().splitlines(True)
        if not updated[-1].endswith("\n"):
            updated[-1] += "\n"
            (dest / p).write_text("".join(updated))
        diff = list(
            unified_diff(original, updated, "a/" + p if original else "/dev/null", "b/" + p)
        )
        assert diff and all(line.endswith("\n") for line in diff)
        changes.extend(diff)
    text = "".join(changes)
    assert "/home/" not in text
    PORT.mkdir(exist_ok=True, parents=True)
    out = PORT / PATCH
    out.write_text(text)
    compat = compatibility(repo)
    subprocess.run(
        ["git", "apply", "--check", "--whitespace=error", out.resolve(), compat.resolve()],
        cwd=repo,
        check=True,
    )
    print(out, hash_of(out))
    guide = f"""KAGE 校正室　build-font の試作
基準は sorane-dev/moji の {PIN}。この差分はカタログを変更しません。
実験用の別の作業ツリーで使ってください。Git のルートで次を実行します。
Cargo 1.98.1 では基準版そのままの feature 継承がエラーになるため、互換用の差分を分けてあります。
すでに修正済みの環境では cargo-1.98.patch を省きます。Cargo.lock は変更しません。
git apply --check cargo-1.98.patch build-font.patch
git apply cargo-1.98.patch build-font.patch
cargo test --locked -p moji-kage-cli --bin moji-kage
cargo test --locked -p moji-kage-font --features verify-raster --lib
cargo run --locked --release -p moji-kage-cli --bin moji-kage -- build-font --help

既存引数に --weight light または --weight medium を足します。
明朝の既定は Regular。--response balanced が太さの学習と内白・黒みの補正を使います。
--otf で各 TTF と同じ場所に CFF1 を追加します。ヒント命令は含みません。
--set all では Light / Medium をファイル名にも付けます。単巻では --out に別々の .ttf を指定します。
Regular は本来の経路を通ります。明朝以外の太さ変更は対象外です。
検証した書体と依存関係、元の Cargo ワークスペースに関する注意は次を参照してください。
https://github.com/sorane-dev/moji/blob/feat/ink-lab/docs/ink-lab-kage.md
モデルの SHA-256　{hash_of(model)}
差分の SHA-256　{hash_of(out)}
互換用差分の SHA-256　{hash_of(compat)}
"""
    with ZipFile(PORT / "kage-build.zip", "w") as z:
        for name, raw in [
            (PATCH, out.read_bytes()),
            (COMPAT, compat.read_bytes()),
            ("README.txt", guide.encode()),
        ]:
            i = ZipInfo(name)
            i.external_attr = 0o100644 << 16
            z.writestr(i, raw, compress_type=ZIP_DEFLATED, compresslevel=9)
    return dest


def exercise(repo, prepared, offline):
    # An independent archive, populated solely from the git object and patch.
    with TemporaryDirectory(dir=LAB.resolve()) as tmp:
        tree = Path(tmp)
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
        with tarfile.open(fileobj=io.BytesIO(raw)) as src:
            src.extractall(tree, filter="data")
        with ZipFile(PORT / "kage-build.zip") as z:
            for key in (PATCH, COMPAT):
                assert z.read(key) == (PORT / key).read_bytes()
        subprocess.run(
            [
                "git",
                "apply",
                "--no-index",
                "--whitespace=error",
                (PORT / PATCH).resolve(),
                (PORT / COMPAT).resolve(),
            ],
            cwd=tree,
            env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tree.parent)},
            check=True,
        )
        for path in EXISTING + ADDITIONS:
            assert hash_of(tree / path) == hash_of(prepared / path), path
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
        for args in (
            ["test", *cli],
            ["test", "-p", "moji-kage-font", "--features", "verify-raster", "--lib"],
            ["build", *cli],
        ):
            subprocess.run(["cargo", *args, *flags], cwd=tree, check=True)
        validate(tree, repo)
        assert hash_of(tree / "Cargo.lock") == hash_of(repo / "Cargo.lock")
        rebuilt = BINARY.with_suffix(".new")
        shutil.copy2(LAB / "target-port/release/moji-kage", rebuilt)
        rebuilt.replace(BINARY)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--model", type=Path, default=PRESET)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--test", action="store_true")
    o = p.parse_args()
    tree = render(o.repo, o.model)
    if o.test:
        exercise(o.repo, tree, o.offline)

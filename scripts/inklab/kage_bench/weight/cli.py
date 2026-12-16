"""Compile and run the opt-in Rust experiment, with a stock Regular control."""

from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess

from sources import hash_of
from ..build import mirror, validate, HERE
from ..probe import DEFAULT, DUMP, IPAMJ, ACGJM, CATALOG, OVERLAY, MINCHO, GOTHIC, LAB
from ..readback import pair
from .build import HOME, SRC

BIN = HOME / "inklab-build"
PRESET = Path("presets/ink-lab/kage-weights/model.json")


def patch(file, pairs):
    s = file.read_text()
    for src, dest in pairs:
        if s.count(src) != 1:
            raise RuntimeError((file, src, s.count(src)))
        s = s.replace(src, dest)
    file.write_text(s)


def prepare(repo, model, *, portable=False):
    dest = mirror(repo, "optical-port" if portable else "optical-cli", (CATALOG, OVERLAY))
    lib = dest / "crates/moji-kage-font/src"
    cli = dest / "crates/moji-kage-cli/src"
    shutil.copyfile(HERE / "font/cff.rs", lib / "cff_proof.rs")
    with (lib / "lib.rs").open("a") as f:
        f.write('\n#[cfg(feature="verify")] pub mod cff_proof;\n')
    for name in ["optical", "option", "preserve"]:
        shutil.copyfile(SRC / (name + ".rs"), cli / (name + ".rs"))
    shutil.copyfile(model, cli / "ink-weights.json")
    patch(
        cli / "main.rs",
        [
            ("mod build_font;", "mod build_font;\nmod optical;\nmod option;\nmod preserve;"),
            (
                "    BuildFont {",
                "    BuildFont {\n        #[command(flatten)]\n        optical: option::OpticalArgs,",
            ),
            ("Command::BuildFont {", "Command::BuildFont {\n            optical,"),
            (
                "build_font::BuildFontArgs {",
                "build_font::BuildFontArgs {\n                    optical,",
            ),
        ],
    )
    patch(
        cli / "build_font.rs",
        [
            (
                "pub struct BuildFontArgs {",
                "pub struct BuildFontArgs {\n    pub optical: crate::option::OpticalArgs,",
            ),
            (
                "pub struct FontBuildManifest {",
                "pub struct FontBuildManifest {\n    pub optical: crate::option::OpticalArgs,",
            ),
            (
                "let full_manifest = FontBuildManifest {",
                "let full_manifest = FontBuildManifest {\n        optical: args.optical,",
            ),
            (
                "enum StyleRenderConfig {",
                "struct StyleRenderConfig { optical: crate::option::Config, base: BaseHand }\nenum BaseHand {",
            ),
            ("impl StyleRenderConfig {", "impl BaseHand {"),
            ("let render_cfg = match args.style {", "let hand = match args.style {"),
            ("=> StyleRenderConfig::Mincho(", "=> BaseHand::Mincho("),
            ("=> StyleRenderConfig::Gothic(", "=> BaseHand::Gothic("),
            (
                "    let default_version = match args.style",
                """    let render_cfg = StyleRenderConfig {
        base: hand,
        optical: crate::option::Config::new(args.optical, args.style==CliStyle::Gothic)?,
    };
    let default_version = match args.style""",
            ),
            (
                "let raw = render_cfg.render(glyph_store, &target.kage_name)?;",
                """let proposal = match &render_cfg.base {
                BaseHand::Mincho(opts) => render_cfg.optical.render(&exp.strokes,&opts.params),
                _ => None
            };
            let raw = match proposal {
                Some(draw) => draw,
                None => render_cfg.base.render(glyph_store, &target.kage_name)?
            };""",
            ),
            (
                "let font_opts = FontBuildOptions {",
                "let (subfamily,weight_class) = render_cfg.optical.name();\n    let font_opts = FontBuildOptions {",
            ),
            (
                'style_name: "Regular".to_string(),',
                "style_name: subfamily.to_owned(),\n        weight_class,",
            ),
            (
                'family_ja.as_ref().map(|_| "Regular".to_string())',
                "family_ja.as_ref().map(|_| subfamily.to_owned())",
            ),
            (
                "    fs::write(out_ttf, &ttf_bytes)?;",
                """    if render_cfg.optical.args.otf {
        let extra=out_ttf.with_extension("otf");
        if out_ttf.extension().is_some_and(|x|x.eq_ignore_ascii_case("otf")) {
            return Err("TTF output must not end in .otf".into());
        }
        let start=Instant::now();
        let otf=moji_kage_font::cff_proof::companion(&ttf_bytes,&entries,&font_opts,false)?;
        fs::write(&extra,&otf)?;
        println!("CFF {} {} {:.6}",extra.display(),otf.len(),start.elapsed().as_secs_f64());
    }
    fs::write(out_ttf, &ttf_bytes)?;""",
            ),
        ],
    )
    if not portable:
        patch(cli.parent / "Cargo.toml", [('name = "moji-kage"', 'name = "inklab-build"')])
    return dest


def build(repo, model, offline):
    dest = prepare(repo, model)
    cmd = [
        "cargo",
        "build",
        "--release",
        "-j2",
        "--target-dir",
        str((LAB / "target").resolve()),
        "-p",
        "moji-kage-cli",
        "--bin",
        "inklab-build",
    ]
    if offline:
        cmd.append("--offline")
    subprocess.run(cmd, cwd=dest, check=True)
    validate(dest, repo)
    HOME.mkdir(parents=True, exist_ok=True)
    shutil.copy2(LAB / "target/release/inklab-build", BIN)


def run(o, label):
    gothic = label == "gothic"
    folder = HOME / ("sample" if o.limit else "fonts") / o.response / label
    folder.mkdir(parents=True, exist_ok=True)
    out = (
        folder
        if o.group == "all"
        else folder
        / ("Bunsen" + ("Gothic" if gothic else "Mincho") + "-" + o.group.upper() + ".ttf")
    )
    cmd = [
        BIN,
        "build-font",
        "--dump",
        o.dump,
        "--ipamj",
        IPAMJ,
        "--acgjm",
        ACGJM,
        "--ai-catalog",
        o.repo / CATALOG,
        "--overlay-kage",
        o.repo / OVERLAY,
        "--params",
        o.repo / (GOTHIC if gothic else MINCHO),
        "--style",
        "gothic" if gothic else "mincho",
        "--set",
        o.group,
        "--verify",
        "true",
        "--out",
        out,
    ]
    if label in ("light", "medium"):
        cmd.extend(
            [
                "--weight",
                label,
                "--response",
                o.response,
                "--family",
                "Ink Lab Weight Test",
                "--family-ja",
                "作字比較用明朝",
            ]
        )
    if not o.ttf:
        cmd.append("--otf")
    if o.limit:
        cmd.extend(["--limit", str(o.limit)])
    with (folder / "build.log").open("w") as f:
        with subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        ) as proc:
            for line in proc.stdout:
                f.write(line)
                if line.startswith(("Built", "CFF", "Wrote", "error", "Error")):
                    print(line.strip(), flush=True)
            if proc.wait():
                raise RuntimeError("build-font failed, see " + str(folder / "build.log"))
    if not o.limit and label in ("regular", "gothic"):
        for ext in [".ttf"] if o.ttf else [".ttf", ".otf"]:
            for path in folder.glob("*" + ext):
                assert hash_of(path) == hash_of(
                    pair(label, path.stem.split("-")[-1], "ttf" if ext == ".ttf" else "cff")
                )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--limit", type=int)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--model", type=Path, default=PRESET)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--ttf", action="store_true")
    p.add_argument("--group", choices=["all", "mj", "gj"], default="all")
    p.add_argument(
        "--response", choices=["stroke", "global", "guarded", "balanced"], default="balanced"
    )
    p.add_argument("jobs", nargs="+", choices=["build", "regular", "light", "medium", "gothic"])
    args = p.parse_args()
    for task in args.jobs:
        if task == "build":
            build(args.repo, args.model, args.offline)
        else:
            run(args, task)

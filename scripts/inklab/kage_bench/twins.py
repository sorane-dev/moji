"""Build isolated, named weight probes and companion CFFs from one ink path.

No flag, environment variable, patch or new font is added to main. The trial
is opt-in via this script. The reference CLI is built separately by build.py.
"""

from pathlib import Path
import os
from argparse import ArgumentParser
import subprocess
import shutil
from .build import HERE, mirror
from .probe import LAB, DEFAULT, MINCHO, GOTHIC, CATALOG, OVERLAY, DUMP, IPAMJ, ACGJM
from sources import hash_of

LABELS = {
    "light": ("Light", 300),
    "regular": ("Regular", 400),
    "medium": ("Medium", 500),
    "gothic": ("Regular", 400),
}

STYLE = """
    let (style_name,weight_class) = match std::env::var("INKLAB_WEIGHT").as_deref(){
        Ok("light")=>("Light",300),
        Ok("medium")=>("Medium",500),
        Ok("regular"|"gothic")=>("Regular",400),
        _=>return Err("invoke the proof through kage_bench.twins".into()),
    };
"""
PROOF = """
    println!("TTF BUILD {:?} {}",ttf_start.elapsed(),ttf_bytes.len());
    for (tag,frac) in [("otf",false),("fine.otf",true)] {
        let cff_start=Instant::now();
        let cff=moji_kage_font::cff_proof::companion(&ttf_bytes,&entries,&font_opts,frac)?;
        println!("CFF BUILD {tag} {:?} {}",cff_start.elapsed(),cff.len());
        if let Some(parent)=out_ttf.parent(){fs::create_dir_all(parent)?;}
        fs::write(out_ttf.with_extension(tag),cff)?;
    }
"""


def build(repo, offline=False):
    dest = mirror(repo, "trial")
    lib = dest / "crates/moji-kage-font/src"
    shutil.copyfile(HERE / "font/cff.rs", lib / "cff_proof.rs")
    with (lib / "lib.rs").open("a") as f:
        f.write('\n#[cfg(feature="verify")] pub mod cff_proof;\n')
    shutil.copyfile(HERE / "font/direct.rs", dest / "crates/moji-kage-cli/src/direct.rs")
    src = dest / "crates/moji-kage-cli/src/build_font.rs"
    s = src.read_text() + '\n#[path="direct.rs"] mod direct;\n'
    anchor = "    fs::write(out_ttf, &ttf_bytes)?;"
    assert s.count(anchor) == 1
    s = s.replace(
        anchor,
        anchor
        + """
    if std::env::var("INKLAB_INSPECT").as_deref()==Ok("1"){
        direct::inspect(out_ttf,&entries,&font_opts)?;
    }
""",
    )
    first = "    let font_opts = FontBuildOptions {"
    second = "    let ttf_bytes = build_ttf(&entries, &ivs_list, &font_opts)?;"
    for a, b in [
        (first, STYLE + first),
        ('style_name: "Regular".to_string(),', "style_name: style_name.to_owned(), weight_class,"),
        (
            'family_ja.as_ref().map(|_| "Regular".to_string())',
            "family_ja.as_ref().map(|_| style_name.to_owned())",
        ),
        (second, "    let ttf_start=Instant::now();\n" + second + PROOF),
    ]:
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    src.write_text(s)
    args = [
        "cargo",
        "build",
        "--release",
        "-p",
        "moji-kage-cli",
        "--target-dir",
        str((LAB / "target").resolve()),
        "-j2",
    ]
    if offline:
        args.append("--offline")
    manifest = dest / "crates/moji-kage-cli/Cargo.toml"
    manifest.write_text(manifest.read_text().replace('name = "moji-kage"', 'name = "inklab-twins"'))
    subprocess.run(args, cwd=dest, check=True)
    shutil.copy2(LAB / "target/release/inklab-twins", LAB / "paired")


def run(label, repo, dump, limit=None, inspect=False):
    gothic = label == "gothic"
    params = (
        repo / GOTHIC
        if gothic
        else (repo / MINCHO if label == "regular" else LAB / (label + ".json"))
    )
    dest = LAB / ("sample" if limit else "inspect" if inspect else "paired-fonts") / label
    dest.mkdir(parents=True, exist_ok=True)
    args = [
        LAB / "paired",
        "build-font",
        "--dump",
        dump,
        "--ipamj",
        IPAMJ,
        "--acgjm",
        ACGJM,
        "--ai-catalog",
        repo / CATALOG,
        "--overlay-kage",
        repo / OVERLAY,
        "--params",
        params,
        "--style",
        "gothic" if gothic else "mincho",
        "--set",
        "all",
        "--verify",
        "true",
        "--out",
        dest,
    ]
    if limit:
        args.extend(["--limit", str(limit)])
    if label in ("light", "medium"):
        args.extend(["--family", "Ink Lab Weight Test", "--family-ja", "作字比較用明朝"])
    subprocess.run(
        args,
        env=dict(os.environ, INKLAB_WEIGHT=label, INKLAB_INSPECT=str(int(inspect))),
        check=True,
    )
    for p in sorted(dest.glob("*.ttf")):
        if label in ("regular", "gothic") and not limit:
            ref = LAB / "fonts" / ("gothic" if gothic else "mincho") / p.name
            if ref.exists():
                assert hash_of(p) == hash_of(ref), p
        for suffix in [".ttf", ".otf", ".fine.otf"]:
            path = p.with_suffix(suffix)
            if inspect and not limit:
                assert hash_of(path) == hash_of(LAB / "paired-fonts" / label / path.name), path
            print(label, path.name, path.stat().st_size, hash_of(path), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--limit", type=int)
    p.add_argument("--inspect", action="store_true")
    p.add_argument("--offline", action="store_true")
    p.add_argument("jobs", nargs="+", choices=["build", *LABELS])
    o = p.parse_args()
    for j in o.jobs:
        if j == "build":
            build(o.repo, o.offline)
        else:
            run(j, o.repo, o.dump, o.limit, o.inspect)

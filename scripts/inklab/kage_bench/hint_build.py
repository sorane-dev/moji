"""Matched CLI builds from an isolated pinned checkout. No production changes."""

import os
from pathlib import Path
from argparse import ArgumentParser
import shutil
import subprocess

from sources import hash_of
from .build import HERE, validate, mirror
from .probe import DEFAULT, LAB, DUMP, IPAMJ, ACGJM, CATALOG, OVERLAY, MINCHO, GOTHIC
from .readback import pair

HOME = LAB / "hints"
METHODS = ["off", "center", "guard", "compact"]
HOOK = """
    let started=std::time::Instant::now();
    use grid::Method;
    let method=match std::env::var("INKLAB_GRID").as_deref(){
        Ok("center")=>Method::Center,
        Ok("guard")=>Method::Guard,
        Ok("compact")=>Method::Compact,
        Ok("off")|Err(_)=>Method::Off,
        Ok(other)=>return Err(FontBuildError::Build(format!("unknown grid {other}"))),
    };
    let mut hinted=0;
    let mut longest=0;
    let mut bytes=0;
    let mut built_glyphs=built_glyphs;
    if method!=Method::Off{
        let bases=ivs_mappings.iter().map(|q|q.base).collect::<std::collections::HashSet<_>>();
        let linked=ivs_mappings.iter().map(|q|q.glyph_name.as_str()).collect::<std::collections::HashSet<_>>();
        for (entry,glyph) in entries.iter().zip(built_glyphs.iter_mut()){
            // Keep a base and all its registered IVS companions together.
            if method==Method::Compact&&(linked.contains(entry.name.as_str())||entry.codepoints.iter().any(|u|bases.contains(u))){continue}
            if let Glyph::Simple(s)=glyph{
                let n=grid::hint(s,m.units_per_em,method);
                if n>0{longest=longest.max(n);bytes+=n;hinted+=1;}
            }
        }
    }
    println!("HINT {method:?} {} {hinted} {bytes} {longest} {}",built_glyphs.len(),started.elapsed().as_nanos());
"""


def build(repo, offline):
    dest = mirror(repo, "hint_source")
    lib = dest / "crates/moji-kage-font/src"
    shutil.copyfile(HERE / "font/grid.rs", lib / "grid.rs")
    src = lib / "builder.rs"
    s = src.read_text() + '\n#[path="grid.rs"] mod grid;\n'
    anchor = "    let mut h_metrics: Vec<LongMetric>"
    for a, b in [
        (anchor, HOOK + anchor),
        (
            "maxp.max_stack_elements = Some(0);",
            "maxp.max_stack_elements=Some(if hinted==0{0}else if method==Method::Compact{4}else{2});",
        ),
        (
            "maxp.max_size_of_instructions = Some(0);",
            "maxp.max_size_of_instructions=Some(longest as u16);",
        ),
        (
            "Flags::BASELINE_AT_Y_0 | Flags::LSB_AT_X_0,",
            "Flags::BASELINE_AT_Y_0 | Flags::LSB_AT_X_0 | if hinted>0{Flags::INSTRUCTIONS_MAY_DEPEND_ON_POINT_SIZE}else{Flags::empty()},",
        ),
    ]:
        assert s.count(a) == 1, a
        s = s.replace(a, b)
    src.write_text(s)
    manifest = dest / "crates/moji-kage-cli/Cargo.toml"
    manifest.write_text(manifest.read_text().replace('name = "moji-kage"', 'name = "inklab-grid"'))
    args = ["--release", "-j2", "--target-dir", str((LAB / "target").resolve())]
    if offline:
        args.append("--offline")
    subprocess.run(
        ["cargo", "test", *args, "-p", "moji-kage-font", "--lib", "grid::tests"],
        check=True,
        cwd=dest,
    )
    subprocess.run(
        ["cargo", "build", *args, "-p", "moji-kage-cli", "--bin", "inklab-grid"],
        check=True,
        cwd=dest,
    )
    validate(dest, repo)
    shutil.copy2(LAB / "target/release/inklab-grid", LAB / "grid")


def run(o, label, method):
    folder = HOME / label / method
    folder.mkdir(exist_ok=True, parents=True)
    sans = label == "gothic"
    args = [
        LAB / "grid",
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
        o.repo / (GOTHIC if sans else MINCHO),
        "--style",
        "gothic" if sans else "mincho",
        "--set",
        "all",
        "--verify",
        "true",
        "--out",
        folder,
    ]
    output = subprocess.run(
        args,
        env=dict(os.environ, INKLAB_GRID=method),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    (folder / "build.log").write_text(output.stdout)
    for line in output.stdout.splitlines():
        if line.startswith(("HINT", "Built", "Wrote")):
            print(label, method, line, flush=True)
    if method == "off":
        for group in ("MJ", "GJ"):
            src = pair(label, group, "ttf")
            assert hash_of(src) == hash_of(folder / src.name)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("jobs", nargs="+", choices=["build", *METHODS])
    p.add_argument(
        "--labels", nargs="+", choices=["regular", "gothic"], default=["regular", "gothic"]
    )
    p.add_argument("--offline", action="store_true")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    o = p.parse_args()
    for job in o.jobs:
        if job == "build":
            build(o.repo, o.offline)
        else:
            for label in o.labels:
                run(o, label, job)

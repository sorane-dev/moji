"""Compile a proof build using a part profile. Never change the source store.

Use the eight approved patches; three shared parts also supply version-pinned
*before* fixtures. The alternate view removes just those corrections in 99s.
A direct root and an out-of-range reference are unchanged. The private name
ends @1 to identify the fixture; it is not a historical GlyphWiki version.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import os
import shutil
import subprocess

from sources import hash_of
from .probe import LAB, DEFAULT, OVERLAY, GOTHIC, MINCHO, DUMP, CATALOG, IPAMJ, ACGJM
from .build import mirror, HERE, validate
from .readback import pair, BINS

HOME = LAB / "profiles"
CONFIG = """#[path="resolver.rs"] mod resolver;
#[path="profile.rs"] mod profile;
"""
HOOK = """
            let view=profiles.profile.view(glyph_store,&target.kage_name)?;
            let exp=view.expand()?;
            let missing_refs=!exp.missing_refs.is_empty();
            let used_history=uses_versioned_history(&view,&target.kage_name);
            let raw=render_cfg.render(&view,&target.kage_name)?;
            profiles.check(glyph_store,&target,render_cfg,&view,&exp,&raw)?;
"""


def build(repo, offline):
    dest = mirror(repo, "sessions")
    cli = dest / "crates/moji-kage-cli"
    for name in ["resolver", "profile"]:
        shutil.copyfile(HERE / "parts" / (name + ".rs"), cli / "src" / (name + ".rs"))
    source = cli / "src/build_font.rs"
    text = source.read_text()
    start = text.index("            let exp = expand_glyph(glyph_store,")
    end = text.index("            let aw =", start)
    text = text[:start] + HOOK + text[end:]
    for a, b in [
        (
            "MemoryGlyphStore, expand_glyph, load_dump_with_history",
            "MemoryGlyphStore, load_dump_with_history",
        ),
        (
            "fn render(&self, store: &MemoryGlyphStore",
            "fn render(&self, store: &(impl GlyphStore + ?Sized)",
        ),
        (
            "fn uses_versioned_history(store: &MemoryGlyphStore",
            "fn uses_versioned_history(store: &(impl GlyphStore + ?Sized)",
        ),
        (
            "    let total_targets = targets.len();",
            "    let profiles=profile::Session::new(store)?;\n    let total_targets = targets.len();",
        ),
        (
            "    let render_cfg = match args.style {",
            "    profile::add_fixtures(&mut store)?;\n    let render_cfg = match args.style {",
        ),
        (
            "    fs::write(out_ttf, &ttf_bytes)?;",
            "    fs::write(out_ttf, &ttf_bytes)?;\n    profiles.write(out_ttf)?;",
        ),
    ]:
        assert text.count(a) == 1, a
        text = text.replace(a, b)
    source.write_text(text + "\n" + CONFIG)
    manifest = cli / "Cargo.toml"
    manifest.write_text(
        manifest.read_text().replace('name = "moji-kage"', 'name = "inklab-components"')
    )
    args = [
        "--release",
        "-p",
        "moji-kage-cli",
        "--bin",
        "inklab-components",
        "--target-dir",
        str((LAB / "target").resolve()),
        "-j2",
    ]
    if offline:
        args.append("--offline")
    subprocess.run(["cargo", "test", *args, "--", "resolver::tests"], cwd=dest, check=True)
    subprocess.run(["cargo", "build", *args], cwd=dest, check=True)
    validate(dest, repo)
    shutil.copyfile(LAB / "target/release/inklab-components", LAB / "parts")
    (LAB / "parts").chmod(0o755)


def prepare(repo):
    HOME.mkdir(exist_ok=True)
    pack = json.loads((repo / OVERLAY).read_text())
    changes = [row for row in pack["patches"] if row["affected_targets"] > 1]
    fixtures = {}
    rules = []
    assert len(changes) == 3
    for row in changes:
        name, _, rev = row["kage_name"].partition("@")
        key = "inklab-before-" + name + "-" + (rev or "live") + "@1"
        fixtures[key] = row["before_kage"]
        selector = dict(kind="range", first=int(rev), last=int(rev)) if rev else dict(kind="latest")
        rules.append(dict(source=name, on=selector, target=key, expect=row["after_kage"]))
    (HOME / "fixtures.json").write_text(json.dumps(fixtures))
    (HOME / "before.json").write_text(json.dumps(dict(name="before", rules=rules)))

    limited = [dict(q, parent="u53dc-02@5") for q in rules if q["source"] == "u5b80-03"]
    assert len(limited) == 1
    (HOME / "limited.json").write_text(json.dumps(dict(name="limited", rules=limited)))


def perform(label, repo, dump, mode):
    active = mode != "stock"
    folder = HOME / mode / label
    folder.mkdir(exist_ok=True, parents=True)
    sans = label == "gothic"
    env = {key: v for key, v in os.environ.items() if not key.startswith("INKLAB_")}
    if active:
        env.update(
            INKLAB_PROFILE=str(HOME / (mode + ".json")),
            INKLAB_PART_FIXTURES=str(HOME / "fixtures.json"),
        )
    args = [
        LAB / "parts",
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
        repo / (GOTHIC if sans else MINCHO),
        "--style",
        "gothic" if sans else "mincho",
        "--set",
        "all",
        "--verify",
        "true",
        "--out",
        folder,
    ]
    subprocess.run(args, env=env, check=True)
    for volume in ("MJ", "GJ"):
        control = pair(label, volume, "ttf")
        output = folder / control.name
        log = json.loads(output.with_suffix(".parts.json").read_text())
        assert log["profile"] == (mode if active else "off")
        print(mode, label, volume, len(log["parents"]), "traces")
        if not active:
            assert not log["parents"] and hash_of(output) == hash_of(control)
        elif volume == "MJ":
            subprocess.run(
                [BINS / "uvs", LAB / "regular/ivs_audit.tsv", IPAMJ, output, folder / "pairs.tsv"],
                check=True,
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("jobs", nargs="+", choices=["build", "stock", "before", "limited"])
    p.add_argument(
        "--labels", nargs="+", choices=["regular", "gothic"], default=["regular", "gothic"]
    )
    o = p.parse_args()
    for job in o.jobs:
        if job == "build":
            build(o.repo, o.offline)
        else:
            prepare(o.repo)
            for label in o.labels:
                perform(label, o.repo, o.dump, job)

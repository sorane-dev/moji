"""Stress-test, not a proposed family of design masters.

Only the thickness controls change. Lengths, angles, spacing, the density law,
and the definitions remain fixed. A displayed problem is a reason to look,
not permission to edit its source.
"""

from pathlib import Path
from argparse import ArgumentParser
import json
import os
import subprocess

from sources import ROOT, hash_of

PIN = "dbb601cd843e9dcc08800463b0e840be700bcc55"
OLD = "02c4690c00c107d0600e193f8d9551b9ac46e1cd"
CATALOG = "crates/moji-kage-editor/public/gj-catalog.json"
OVERLAY = "data/public-kage-patches.json"
MINCHO = "presets/mincho-v6.json"
GOTHIC = "presets/gothic-v4.json"
DRIVERS = (
    "horiz_half_w",
    "vert_half_w",
    "curve_half_w",
    "right_sweep_start_w",
    "right_sweep_max_w",
    "dot_start_w",
    "dot_end_w",
    "sweep_tip_w",
)
WEIGHTS = {"light": 0.84, "regular": 1.0, "medium": 1.16}
LAB = Path(os.environ.get("INKLAB_KAGE_WORK", ROOT / "kage"))
DEFAULT = Path("work/inklab-kage")
DUMP = Path("work/type-lab/sources/glyphwiki/dump_newest_only.txt")
IPAMJ = ROOT / "sources/ipamj-reference-font/ipamjm00601.zip"
ACGJM = ROOT / "sources/gj-reference-font/acgjm-20260818.zip"


def prepare(repo=DEFAULT, dump=DUMP):
    LAB.mkdir(parents=True, exist_ok=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    if git("rev-parse", "HEAD").decode().strip() != PIN:
        raise RuntimeError(f"Supply a separate checkout of {PIN}")
    git(
        "diff",
        "--exit-code",
        "--quiet",
        "HEAD",
        "--",
        "crates",
        "Cargo.toml",
        "Cargo.lock",
        "presets",
        "data",
        "site/public/fit-gap/index.html",
    )
    old = LAB / "previous.json"
    old.write_bytes(git("show", f"{OLD}:{CATALOG}"))
    inputs = [dump, dump.with_name("dump.tar.gz"), IPAMJ, ACGJM, old]
    if dump.with_name("dump_all_versions.txt").exists():
        inputs.append(dump.with_name("dump_all_versions.txt"))
    inputs.extend(repo / t for t in [CATALOG, OVERLAY, MINCHO, GOTHIC])
    src = json.loads((repo / MINCHO).read_text())["params"]
    for label, gain in WEIGHTS.items():
        params = {q: v * gain if q in DRIVERS else v for q, v in src.items()}
        assert set(DRIVERS) <= set(src)
        target = LAB / (label + ".json")
        target.write_text(json.dumps(params, sort_keys=True, indent=1) + "\n")
        if gain == 1:
            assert src == json.loads(target.read_text())
        inputs.append(target)
    meta = dict(
        engine=PIN,
        previous=OLD,
        inputs={p.name: hash_of(p) for p in inputs},
        fields=DRIVERS,
        factors=WEIGHTS,
    )
    (LAB / "inputs.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def command(label, repo=DEFAULT, dump=DUMP):
    return [
        LAB / "target/release/moji-kage",
        "quality-audit",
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
        "--gothic-params",
        repo / GOTHIC,
        "--mincho-params",
        repo / MINCHO if label == "regular" else LAB / (label + ".json"),
        "--out-dir",
        LAB / label,
    ]


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("parts", nargs="*", choices=[*WEIGHTS, "prepare"])
    o = p.parse_args()
    print(prepare(o.repo, o.dump))
    for label in o.parts:
        if label != "prepare":
            subprocess.run(command(label, o.repo, o.dump), check=True)

"""Build Bunsen Mincho OFL Regular from five pinned OFL fonts."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import cv2
from noto_parts import check

from .. import geometry
from ..repertoire import read_ivs
from . import build, finishing, nonhan, package, sources


def compile_collection(root, folder, sequences):
    name = build.PACKAGE
    check(
        not (root / name).exists() and not (root / (name + ".zip")).exists(),
        f"Output already exists: {root / name}",
    )
    with (
        TemporaryDirectory(dir=root) as temporary,
        sources.inputs(folder) as (noto, latin),
    ):
        out = Path(temporary) / name
        (out / "DATA").mkdir(parents=True)
        pairs = sources.read_tables()
        print("Preparing five OFL font files", flush=True)
        mj, gj = sources.plans(noto, latin, folder, pairs)
        build.order_mj(mj)
        nonhan.extend(mj, noto, latin)
        base = SimpleNamespace(style="Serif", mj=mj.tables(), gj=gj.tables())
        repairs, _ = geometry.normalize(base, out)
        repairs["MJ"].update(finishing.finish(mj, noto))
        plans = (mj, gj)
        _, counts, rules = build.write(out, plans, pairs, noto, latin, sequences)
        package.package(out, plans, noto, folder, counts, rules, repairs)
        archive = out.parent / (name + ".zip")
        out.rename(root / name)
        archive.rename(root / archive.name)
        print("Verified", root / archive.name, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="pinned input cache")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    root = args.output
    root.mkdir(exist_ok=True, parents=True)
    ivd = args.folder / "IVD_Sequences.txt"
    sequences = read_ivs(ivd)
    compile_collection(root, args.folder, sequences)


if __name__ == "__main__":
    main()

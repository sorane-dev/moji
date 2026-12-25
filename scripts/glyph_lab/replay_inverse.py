"""Recreate the two fixed MJ splits and train the original image-to-KAGE controls."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
INPUTS = {
    "glyphwiki/dump_newest_only.txt": "a19d114f52c42d519487fbbefa981dba5570bba35f2fb55c4f3bbc167b1fc759",
    "ipamj-reference-font/ipamjm.ttf": "a3e84f495f3c388db7a1473bf1985c1c076d0c814100f10a027ca6853eb1e8cb",
    "fonts/NotoSerifCJK-Regular.ttc": "5d9c31a059600193c9d7968a998bde886ccdc77e934006ad243b41794c496a7d",
}
UNIHAN = "f7a48b2b545acfaa77b2d607ae28747404ce02baefee16396c5d2d7a8ef34b5e"
RADICALS = "280e832caad96d4940dcdf76196bc99b8aff1a3f06bcd464d4cc7b09d9abfede"
SPLITS = {
    "radical": (
        "paired-v1",
        "f8c124f0cce7c519b40f9922dcac358f219b5720445d8be46085399867f0b132",
    ),
    "parent": (
        "parent-v1",
        "146fd5396a41caf2fc57ed8cef6456729731490e1480ff3fd430231ff518a497",
    ),
}
VIEWS = ["kage_mincho", "kage_gothic", "ipamj", "noto_serif"]
COUNTS = {"train": 1600, "validation": 96, "test": 96}


def check_file(path, expected):
    with path.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != expected:
            raise ValueError(f"unexpected SHA-256 for {path}")


def check_split(path, mode):
    doc = json.loads(path.read_text())
    # Early manifests predate split_mode. The digest below still binds the mode.
    if doc.get("split_mode", mode.title()) != mode.title() or doc["views"] != VIEWS:
        raise ValueError(f"incorrect split or views: {path}")
    parts = doc["splits"]
    if {k: len(v) for k, v in parts.items()} != COUNTS:
        raise ValueError(f"incorrect sample counts: {path}")
    fields = ("id", "codepoint", "source", "kage", "radical")
    for field in fields:
        if field == "radical" and mode == "parent":
            continue
        groups = [{row[field] for row in rows} for rows in parts.values()]
        if any(a & b for a, b in combinations(groups, 2)):
            raise ValueError(f"overlapping {field}: {path}")
    # Preserve training order and labels. Raster agreement is floating point.
    labels = {k: [[r[f] for f in fields] for r in rows] for k, rows in parts.items()}
    encoded = json.dumps(labels, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != SPLITS[mode][1]:
        raise ValueError(f"changed examples, order or labels: {path}")
    return parts


def extract_radicals(archive, dest):
    with ZipFile(archive) as zipped, zipped.open("Unihan_IRGSources.txt") as src:
        data = bytearray()
        for line in src:
            m = re.match(rb"U\+([0-9A-F]+)\tkRSUnicode\t(\d+)", line)
            if m:
                data.extend(m[1] + b"\t" + m[2] + b"\n")
    if hashlib.sha256(data).hexdigest() != RADICALS:
        raise ValueError("primary radical table does not match the baseline")
    with dest.open("xb") as out:
        out.write(data)


def experiments(mode, folder):
    more = ["--warmup-epochs", "12", "--continuation-epochs", "24"]
    if mode == "parent":
        yield "spatial", ["--spatial", *more]
    else:
        yield "synthetic-mixed", []
        initial = ["--initial", folder / "synthetic-warmup.bpk"]
        yield "jitter", [*initial, "--history-jitter", ".025"]
        yield "queries", [*initial, "--parallel-queries"]
        yield "paired", [*initial, "--pair-weight", ".2"]
        yield "spatial", ["--spatial"]
        cont = [
            "--spatial",
            "--spatial-initial",
            folder / "spatial.bpk",
            "--continuation-epochs",
            "24",
        ]
        yield "long", cont
        yield "real", [*cont, "--spatial-real-only"]
        render = [*cont, "--spatial-render-weight", ".8"]
        yield "render", render
        yield "joints", [*render, "--spatial-joint-weight", "8"]
    yield "program", ["--program", *more]


def measure(cmd, log, vram):
    def used():
        return int(vram.read_text()) if vram else None

    start = time.monotonic()
    initial = peak = used()
    with log.open("xb") as output:
        print(log, flush=True)
        with subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT) as job:
            try:
                while job.poll() is None:
                    if vram:
                        peak = max(peak, used())
                    time.sleep(0.1)
            except BaseException:
                job.terminate()
                raise
        if job.returncode:
            raise RuntimeError(f"training exited with {job.returncode}, see {log}")
    return {
        "seconds": round(time.monotonic() - start, 2),
        "device_bytes_initial": initial,
        "device_bytes_peak": peak,
    }


def build(*artifacts):
    target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve()
    subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--locked",
            "-p",
            "moji-kage-ai-cli",
            "--features",
            "moji-kage-ai/wgpu",
            *artifacts,
            "--target-dir",
            target,
        ],
        cwd=ROOT,
        check=True,
    )
    return target / "release"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("stage", choices=["prepare", "train"])
    parser.add_argument("--sources", default=ROOT / "work/type-lab/sources", type=Path)
    parser.add_argument(
        "--unihan", default=ROOT / "work/issue-133/Unihan-17.0.0.zip", type=Path
    )
    parser.add_argument(
        "--vram", type=Path, help="optional device mem_info_vram_used file"
    )
    args = parser.parse_args()
    root = args.output.resolve()
    for path, sha in INPUTS.items():
        check_file(args.sources / path, sha)
    dump = args.sources / "glyphwiki/dump_newest_only.txt"
    ipamj = args.sources / "ipamj-reference-font/ipamjm.ttf"
    noto = args.sources / "fonts/NotoSerifCJK-Regular.ttc"
    radicals = root / "radicals.tsv"
    if args.stage == "prepare":
        check_file(args.unihan, UNIHAN)
        root.mkdir(parents=True, exist_ok=False)
        extract_radicals(args.unihan, radicals)
    else:
        check_file(radicals, RADICALS)
        for mode, (directory, _) in SPLITS.items():
            folder = root / directory
            check_split(folder / "frozen-split.json", mode)
            check_split(folder / "split.json", mode)
            if any(
                p.name not in {"split.json", "frozen-split.json"}
                for p in folder.iterdir()
            ):
                raise FileExistsError(f"use a fresh run directory: {folder}")
    release = build("--example", "mj_inverse")
    for mode, (directory, _) in SPLITS.items():
        folder = root / directory
        cmd = [
            release / "examples/mj_inverse",
            "--device",
            "wgpu",
            "--dump",
            dump,
            "--ipamj",
            ipamj,
            "--noto",
            noto,
            "--radicals",
            radicals,
            "--split",
            mode,
            "--out",
            folder,
        ]
        split = folder / "split.json"
        if args.stage == "prepare":
            subprocess.run([*cmd, "--data-only"], check=True)
            check_split(split, mode)
            (folder / "frozen-split.json").write_bytes(split.read_bytes())
            continue
        for name, flags in experiments(mode, folder):
            stats = measure([*cmd, *flags], folder / f"{name}.log", args.vram)
            check_split(split, mode)
            with (folder / "timings.jsonl").open("a") as out:
                print(json.dumps({"name": name, **stats}), file=out)


if __name__ == "__main__":
    main()

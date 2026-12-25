"""Use an independent block of training characters for learning outline finishing."""

import argparse
import hashlib
import random
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import read
from detail_eval import as128, from_masks, model
from font_teacher import verify
from highres import images
from metrics import save_json
from natural import FAMILIES, reserve
from prepare import ROOT, digest, split
from study import check_spec


def family_data(root, family, radicals, count, side):
    table = {
        int(cp, 16): int(r)
        for cp, r in (line.split() for line in radicals.read_text().splitlines())
    }
    all_codes = set()
    seen = set()
    for part in ("train", "validation", "test"):
        folder = root / family / part
        meta = read(folder / "manifest.json")
        for r in meta["rows"]:
            all_codes.add(r["codepoint"])
        for i, view in enumerate(("src", "dst")):
            for tile in images(folder, view, 128):
                seen.add((family, i, hashlib.sha256(tile).digest()))
    available = [
        cp
        for cp in sorted(table)
        if cp not in all_codes and split(table[cp]) == "train"
    ]
    random.Random(463).shuffle(available)
    rows = []
    src, target = [], []
    faces = {family: [ft.Face(str(font), index=0) for font in FAMILIES[family]]}
    for cp in available:
        data = reserve(faces, cp, seen)
        if data is None:
            continue
        src.append(data[family][side][0])
        target.append(data[family][256][1])
        rows.append({"id": f"U+{cp:04X}", "codepoint": cp, "radical": table[cp]})
        if len(rows) == count:
            break
    if len(rows) != count:
        raise ValueError(f"only {len(rows)} additional {family} training pairs")
    return rows, np.stack(src), np.stack(target)


def build(root, family, radicals, native=False):
    natural = family in FAMILIES
    side = 256 if native else 128
    corpus = root / family if natural else root
    path = corpus / "train"
    directory = corpus / ("finish/native/train" if native else "finish/train")
    directory.mkdir(exist_ok=True, parents=True)
    original = read(path / "manifest.json")
    base = model(root / (f"{family}-detail" if natural else "polish128"), 8)
    check_spec(base)
    seen = read(Path(base["checkpoint"]).parent / "training.json")[-1]
    end = seen["offset"] + seen["pairs"]
    if (
        seen["offset"]
        or Path(seen["input"]).resolve() != (path / "src128.raw").resolve()
        or base["side"] != 128
        or base["guide"]
    ):
        raise ValueError("unexpected stage-one inputs")
    if natural:
        if end != len(original["rows"]) or any(
            digest(Path(k)) != v for k, v in original["sources"].items()
        ):
            raise ValueError("unexpected natural pair source")
        rows, src, teacher = family_data(
            root, family, radicals, 4096 if family == "noto" else 512, side
        )
    else:
        verify(root, "gothic")
        samples = slice(end, end + 6144)
        rows = original["rows"][samples]
        src = images(path, "src", side)[samples]
        teacher = np.memmap(path / "gothic256.raw", np.uint8, "r").reshape(
            -1, 256, 256
        )[samples]
    if (
        not rows
        or len(src) != len(teacher)
        or any(split(r["radical"]) != "train" for r in rows)
        or {r["codepoint"] for r in rows}
        & {r["codepoint"] for r in original["rows"][:end]}
    ):
        raise ValueError("refiner must use new training characters")
    print("prior inference", len(rows), flush=True)
    before = from_masks(base, as128(src))
    meta = {
        "base": base,
        "source": digest(path / "manifest.json"),
        "rows": rows,
        "masks": {},
    }
    for name, data in ((f"src{side}", src), ("prior128", before), ("dst256", teacher)):
        out = directory / (name + ".raw")
        data.tofile(out)
        meta["masks"][out.name] = digest(out)
    save_json(directory / "manifest.json", meta)
    print(directory, len(rows), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("family", choices=[*FAMILIES, "bunsen"])
    p.add_argument(
        "--radicals", type=Path, default=ROOT / "work/issue-133/inverse/radicals.tsv"
    )
    p.add_argument("--native", action="store_true")
    a = p.parse_args()
    build(a.root, a.family, a.radicals, a.native)

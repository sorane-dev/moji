"""Use the small cross-family outline model without PyTorch, GPU or network.

python scripts/inklab/family.py --style mincho --profile bold --text 杜松樺 --out work/min
python scripts/inklab/family.py --style gothic --width 32 22 --text 申州 --out work/kuchi
python scripts/inklab/family.py --source curves.json --goal refs.png --out work/own
python scripts/inklab/family.py --edits family.json --text 杜桜 --out work/add
"""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image

from cubic import build_otf
from cut_export import metadata, freeze
from family_job import STYLES, METHODS, configure, preview
from family_port import KIT
from sources import hash_of


def make(a, folder):
    job = configure(a)
    method = job.method
    result = job.summary()
    src = folder / "Sources"
    src.mkdir()
    for name in job.info["licenses"]:
        copyfile(job.kit / "licenses" / name, src / name)
    for j, notice in enumerate(a.notice):
        copyfile(notice, src / f"input-{j + 1}.txt")
    raw = job.provenance.get("source", {}).get("names")
    custom = bool(raw) or a.guide is not None or a.goal is not None
    # A user-supplied source does not inherit the bundled examples' license.
    # Preserve the supplied font metadata and provide the input file notices.
    copyright = job.info["notice"] if not raw else raw.get("0")
    notice = None if custom else copyright
    svg = folder / "svg"
    svg.mkdir()
    digest = sha256()
    shapes = {}
    images = []
    log = {}
    for c in job.text:
        glyph = job.draw(c)
        lines = glyph.shapes(method)
        shapes[ord(c)] = lines
        path = svg / f"U+{ord(c):04X}.svg"
        path.write_text(glyph.proof(method))
        digest.update(c.encode())
        digest.update(path.read_bytes())
        xy = glyph.master(method)
        if not (abs(xy.astype(float)) <= 8000).all():
            raise ValueError("輪郭が範囲外です　" + c)
        values = glyph.analyze(method)
        values.update(origin=job.source(c), outside=bool((xy < 0).any() or (xy > 1000).any()))
        log[c] = values
        if len(images) < 96:
            images.append(glyph.pixels(xy))
    result["letters"] = log
    result["checked"] = len(shapes)
    tag = digest.hexdigest()[:12].upper()
    name = "Ink Lab Design " + job.style[0].upper() + tag
    data = build_otf(shapes, name, notice, preserve=True)
    if custom:
        with TTFont(BytesIO(data), recalcTimestamp=False) as f:
            metadata(f, {0: copyright, **({13: raw.get("13"), 14: raw.get("14")} if raw else {})})
            data = freeze(f)
    target = folder / "design.otf"
    target.write_bytes(data)
    result["file"] = hash_of(target)
    with TTFont(target, checkChecksums=2) as f:
        assert set(f.getBestCmap()) == set(shapes) | {32}
        assert f["maxp"].numGlyphs == len(shapes) + 2
        for c in shapes:
            g = f.getBestCmap()[c]
            assert f["hmtx"][g][0] == f["vmtx"][g][0] == 1000
    width = min(12, len(images))
    h = (len(images) + width - 1) // width
    sheet = np.full((h * 144, width * 144), 255, np.uint8)
    for j, photo in enumerate(images):
        x, y = (j % width) * 144 + 8, (j // width) * 144 + 8
        sheet[y : y + 128, x : x + 128] = 255 - photo
    Image.fromarray(sheet).save(folder / "proof.png")
    if a.save_sheet:
        preview(job.chart).save(folder / "sheet.png")
    (folder / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )
    (folder / "README.txt").write_text(
        "作字実験室　一字の直しを全体に\n"
        + name
        + "　全角1,000単位、上から880が横組みの基準です。\n"
        + "試験用です。点の反転や消失、画の交差、字形、収録字の識別を確認してください。\n"
        + "proof.png は先頭96字まで。各字の検査結果・入力の記録は report.json にあります。\n"
        + (
            "持ち込んだ原稿や手本を含みます。再配布前に各入力の出典と利用条件を確認してください。\n"
            if custom
            else "書体の利用条件は SIL OFL 1.1。Sources に資料と出典があります。\n"
        )
    )
    return result


def parser():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--style", choices=STYLES)
    p.add_argument("--method", choices=METHODS)
    p.add_argument("--text")
    p.add_argument("--query", action="store_true", help="収録原稿の633字を使う")
    p.add_argument("--source", type=Path, help="作りかけの輪郭が入ったフォントか curves.json")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--goal", type=Path, help="手本16字を含むフォントか4×4の PNG")
    p.add_argument("--goal-index", type=int, default=0)
    p.add_argument("--guide", type=Path, help="基準の16字。指定がなければ同梱の原稿")
    p.add_argument("--guide-index", type=int, default=0)
    p.add_argument("--refs", help="16字からの部分集合")
    p.add_argument("--profile", choices=["regular", "bold", "none"])
    p.add_argument(
        "--width", nargs=2, type=int, metavar=("VERT", "HORIZ"), help="口の縦画と横画の太さの増減"
    )
    p.add_argument("--edits", type=Path, help="単独版からの family.json")
    p.add_argument("--save-sheet", action="store_true", help="手本を画像として残す")
    p.add_argument("--notice", action="append", default=[], type=Path)
    p.add_argument("--out", type=Path, required=True)
    return p


def run(a):
    out = a.out
    if out.exists() or out.is_symlink():
        raise ValueError("未使用の出力先を指定してください　" + str(out))
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / "job"
        dest.mkdir()
        result = make(a, dest)
        dest.rename(out)
    print(out / "design.otf", result["style"], result["method"], result["checked"], result["file"])
    return result


if __name__ == "__main__":
    p = parser()
    try:
        run(p.parse_args())
    except (KeyError, IndexError, ValueError, FileNotFoundError) as e:
        p.error(str(e))

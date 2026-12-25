"""Replay fixed-image inference from PNG files in different batch orders.

Leave only the admitted observations in the input directory. Compare each
glyph in the exported subset to the separately compiled whole-catalogue proof.
This also exercises the case where a difficult glyph is processed alone.
"""

import argparse
import tempfile
from pathlib import Path

import freetype as ft
import numpy as np
import torch
from comparison import read
from editions import FOLDERS, PRINT
from editions import WEB as WEB_EDITION
from fontTools.ttLib import TTFont
from metrics import save_json
from outline import set_origin
from PIL import Image
from prepare import digest, render
from proof import FINE, experiment_path
from qa_data import load
from quality import metrics
from scale_collect import PANELS
from specimen import FIXED, SINGLE_FINE, build

REGRESSION = (
    "gj000557",
    "gj000584",
    "gj001453",
    "gj006770",
    "gj000630",
    "gj001476",
    "gj002927",
    "gj005480",
    "gj007638",
    "gj008418",
    "gj006895",
    "gj002940",
)


def cases(root, teacher, mode):
    ids = teacher.ids
    selected = [ids.index(k) for k in REGRESSION]
    selected.extend([0, len(ids) - 1])
    if mode in PRINT:
        record = read(experiment_path(root, mode).parent / "gj" / f"{mode}-moves.json")
        selected.extend(int(j) for j in record["edits"])
    if mode in ("series13", "anchor13", *FOLDERS):
        data = read(experiment_path(root, mode).parent / "gj" / f"{mode}.json")
        selected.extend(
            np.flatnonzero(np.asarray(data["correction"]) > 9000)[:3].tolist()
        )
    if mode in FINE:
        # Cross both the 32-tile feature block and the 40-tile tracing block.
        data = read(experiment_path(root, mode).parent / "gj" / f"{mode}.json")
        selected.extend(ids.index(k) for k in data["input_failures"][:3])
        selected.extend(np.flatnonzero(data["correction"])[:6].tolist())
        selected.extend(range(48))
        return list(dict.fromkeys(selected))[:43]
    for group, label in (
        ("precision", "precise10"),
        ("precision", "precise13"),
        ("lattice", "lattice13"),
        ("display", "display13"),
        ("press", "press13"),
    ):
        p = root / group / "gj" / f"{label}-moves.json"
        if p.is_file():
            selected.extend(ids.index(k) for k in read(p)["moved"][:2])
    return list(dict.fromkeys(selected))


def photos(teacher, mode, sizes, selected, dst):
    files = []
    for i in selected:
        f = dst / teacher.ids[i]
        if mode not in SINGLE_FINE:
            f.mkdir()
        else:
            f = f.with_suffix(".png")
        files.append(f)
        for s in sizes:
            set_origin(teacher.face, s)
            ink = render(teacher.face, teacher.gids[i], s)
            Image.fromarray(255 - ink).save(
                f if mode in SINGLE_FINE else f / f"{s}.png"
            )
    if mode in WEB_EDITION:
        from browser_audit import SIZES as WEB
        from browser_audit import draw, master
        from canvas_fit import chrome

        request = [teacher.ids[i] for i in selected]
        supplied, _ = draw(master(request), len(files), WEB, chrome())
        for s, tiles in supplied.items():
            for p, x in zip(files, tiles, strict=True):
                Image.fromarray(255 - x).save(p / f"chrome-{s}.png")
    return files


def programs(path, indices):
    with TTFont(path) as font:
        cff = font["CFF "].cff.topDictIndex[0]
        cmap = font.getBestCmap()
        return [cff.CharStrings[cmap[i + 0xF0000]].bytecode for i in indices]


def check(root, bundle, mode, teacher, dest):
    folder = root / f"proof-{mode}"
    doc = read(folder / "manifest.json")
    font = folder / "gj-local-preview.otf"
    if (
        doc["font"] != digest(font)
        or doc["selection"] != digest(experiment_path(bundle, mode))
        or doc["experiment"] != mode
        or len(teacher.ids) != doc["glyphs"]
    ):
        raise ValueError("wrong proof for this model")
    reference = ft.Face(str(font))
    sizes = doc["inputs"]
    selected = cases(root, teacher, mode)
    out = dest / mode
    out.mkdir()
    files = photos(teacher, mode, sizes, selected, out)
    count = 0
    misses = {}
    ns = len(selected)
    for label, order in (
        ("forward", list(range(ns))),
        ("reversed", list(range(ns - 1, -1, -1))),
        ("single", [0]),
    ):
        idx = [selected[k] for k in order]
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            dst = Path(tmp) / "output"
            build(bundle, mode, [files[k] for k in order], dst)
            report = read(dst / "manifest.json")
            result = dst / "local-preview.otf"
            if (
                report["winding_diagnostic"] != mode.startswith("signed")
                or report["sha256"] != digest(result)
                or report["model"] != doc["selection"]
            ):
                raise ValueError("incorrect manifest")
            actual = ft.Face(str(result))
            records = report["rows"]
            if len(records) != len(idx):
                raise ValueError("lost a glyph")
            bad = [[] for i in idx]
            for s in PANELS:
                for face in (actual, reference, teacher.face):
                    set_origin(face, s)
                for pos, j in enumerate(idx):
                    a = render(reference, reference.get_char_index(0xF0000 + j), s)
                    b = render(actual, actual.get_char_index(0xF0000 + pos), s)
                    if not np.array_equal(a, b):
                        raise ValueError(
                            (mode, label, s, teacher.ids[j], np.count_nonzero(a != b))
                        )
                    count += 1
                    if s in sizes:
                        original = render(teacher.face, teacher.gids[j], s)
                        if metrics(original, a)["changed"]:
                            bad[pos].append(s)
            for k, (pa, pb) in enumerate(
                zip(programs(font, idx), programs(result, range(len(idx))), strict=True)
            ):
                if not pa or pa != pb:
                    raise ValueError(
                        ("different CFF charstring", mode, label, teacher.ids[idx[k]])
                    )
                r = records[k]
                if (
                    set(r["sha256"]) != set(map(str, sizes))
                    or set(r["fit"]) != set(r["sha256"])
                    or r["unresolved_sizes"] != sorted(bad[k])
                    or r["overflow"]
                ):
                    raise ValueError(
                        ("misreported result", mode, label, teacher.ids[idx[k]])
                    )
                if mode in WEB_EDITION:
                    from browser_audit import SIZES as WEB

                    if set(r["canvas_fit"]) != set(map(str, WEB)) or any(
                        r["canvas_sha256"][str(s)]
                        != digest(files[order[k]] / f"chrome-{s}.png")
                        for s in WEB
                    ):
                        raise ValueError("misreported browser inputs")
                if bad[k]:
                    misses[teacher.ids[idx[k]]] = bad[k]
    result = {
        "font": doc["font"],
        "selection": doc["selection"],
        "inputs": sizes,
        "ids": [teacher.ids[k] for k in selected],
        "renderings": count,
        "programs": ns * 2 + 1,
        "unresolved": misses,
    }
    print(
        mode,
        "identical renderings",
        count,
        "original disagreements",
        misses,
        flush=True,
    )
    save_json(out / "checked.json", result)
    return result


def main(root, bundle, dest, modes):
    torch.set_num_threads(1)
    _, teacher, _ = load(root, "gj")
    dest.mkdir(parents=True, exist_ok=False)
    results = {k: check(root, bundle, k, teacher, dest) for k in modes}
    save_json(
        dest / "summary.json",
        {"bundle": digest(bundle / "bundle.json"), "modes": results},
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for key in ("root", "bundle", "dest"):
        ap.add_argument(key, type=Path)
    ap.add_argument(
        "--modes", choices=(*FIXED, *FINE), nargs="+", default=(*FIXED, *FINE)
    )
    a = ap.parse_args()
    main(a.root, a.bundle, a.dest, a.modes)

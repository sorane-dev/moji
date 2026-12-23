"""Apply the frozen IPAmj reconstruction to independent renderers and typefaces."""

import argparse
import json
from pathlib import Path

import freetype as ft
import numpy as np
from contours import FONT_ARGS, issue_counts
from fidelity import TRACES, trial
from highres import images
from metrics import save_json
from natural import FAMILIES
from outline import compile_otf, set_origin
from prepare import digest, render
from projection import project
from quality import SIZES, compare


def review(root, family, view):
    folder = root / family / "validation"
    meta = json.loads((folder / "manifest.json").read_text())
    rows = meta["rows"]
    ids = [r["id"] for r in rows]
    font = FAMILIES[family][int(view == "dst")]
    if digest(font) != meta["sources"][str(font)]:
        raise ValueError("changed font")
    data = images(folder, view, 256)
    paths, cost = project(root, data)
    predictions, size, over = compile_otf(paths, SIZES, font_args=FONT_ARGS)
    face = ft.Face(str(font), index=0)
    refs = {}
    for s in SIZES:
        outside = []
        set_origin(face, s)
        refs[s] = np.stack(
            [
                render(face, face.get_char_index(row["codepoint"]), s, outside)
                for row in rows
            ]
        )
        if outside:
            raise ValueError("reference exceeds the em")
    if not np.array_equal(refs[256], data):
        raise ValueError("different alignment")
    summary = {
        "source": digest(font),
        "manifest": digest(folder / "manifest.json"),
        "selection": digest(root / "projection/selection.json"),
        "rows": len(rows),
    }
    for name in ("previous", "cubic8", "model"):
        if name == "model":
            result = issue_counts(compare(refs, predictions, over, ids))
            result.update(bytes=size, flagged=int((cost > 0).sum()))
        else:
            result = trial(data, refs, ids, TRACES[name], font)
        result.pop("rows")
        summary[name] = result
        print(
            family,
            view,
            name,
            result["passed"],
            round(result["sizes"]["128"]["iou"], 5),
            result["bytes"],
            flush=True,
        )
    save_json(root / "projection" / f"{family}-{view}.json", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--families", choices=FAMILIES, nargs="+", default=list(FAMILIES))
    a = p.parse_args()
    for family in a.families:
        for view in ("src", "dst"):
            review(a.root, family, view)

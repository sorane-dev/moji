"""Interactive proof of native CFF components and generated field previews."""

from pathlib import Path
import argparse
import json

from composer import Composer
from cubic import build_otf
from fontout import credits
from pieces_data import Pieces, STYLES
from print_data import Face
from sources import ROOT
from viewer import write_page, read, pack_json, gray64
import numpy as np

EXAMPLES = "⿰禾雲 ⿰雲禾 ⿰雨虹 ⿱雨虹 ⿰虹雨 ⿱虹雨 ⿱日月 ⿰木ア ⿰糸樂 ⿱龍雲 ⿰氵⿱日月 ⿱木⿰木木 ⿰魚桜 ⿰桜魚 ⿱雨猫 ⿱猫雨 ⿰風春 ⿰春風 ⿱⿰日月山 ⿱山⿰日月".split()


def candidates(root):
    matches = {t: [] for t in EXAMPLES}
    for line in (root / "sources/IDS.TXT").read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith("U+"):
            continue
        _, ch, *parts = line.split("\t")
        for part in parts:
            ids = part.partition("$")[0].removeprefix("^")
            if ids in matches and ch not in matches[ids]:
                matches[ids].append(ch)
    return matches


def output(root, style, split):
    calc = root / ("cubic-" + split)
    shape = root / ("assembly-" + split)
    variant = json.loads(read(calc / "summary.json"))["variant"]
    details = json.loads(read(calc / (style + ".json")))
    with np.load(calc / (style + ".npz")) as ab, np.load(shape / (style + ".npz")) as ac:
        fields = {k: ac[k] for k in ["half", "context", "no_donor", "borrow", "net"]}
        for k, rec in enumerate(details):
            rec["split"] = split
            rec["images"] = {key: gray64(255 - col[k]) for key, col in fields.items()}
            rec["score"] = {
                v: float(ab[variant + "_" + v][k])
                for v in ("iou", "area_pp", "combined", "retrieve")
            }
    return details


def examples(root, style, matches):
    dest = root / "cubic-examples"
    dest.mkdir(exist_ok=True, parents=True)
    folder = dest / "fonts"
    path = folder / ("InkLabCustom" + ("Sans" if style == "gothic" else "Serif") + ".otf")
    with Composer(root, style) as comp:
        result = [comp.build(t) for t in EXAMPLES]
        notice = credits([comp.file], folder)
        shapes = {0xE000 + i: sum(v["paths"], []) for i, v in enumerate(result)}
        path.write_bytes(
            build_otf(
                shapes, "Ink Lab Custom " + ("Sans" if style == "gothic" else "Serif"), notice
            )
        )
        face = Face(path)
        extra = []
        for i, entry in enumerate(result):
            t = EXAMPLES[i]
            assert face.draw(chr(i + 0xE000)) is not None
            r = entry["meta"]
            extra.append(
                dict(
                    r,
                    split="examples",
                    char="",
                    cp=0xE000 + i,
                    matches=matches[t],
                    score=None,
                    images={
                        "context": gray64(255 - entry["layout"]),
                        "borrow": gray64(255 - entry["borrow"]),
                        "net": gray64(255 - entry["alpha"]),
                    },
                )
            )
        (dest / (style + ".json")).write_text(json.dumps(extra, ensure_ascii=False))
    return extra


def run(root=ROOT, pilot=False):
    bank = Pieces(root)
    matches = candidates(root)
    sections = ["gallery"] if pilot else ["gallery", "test"]
    main = "gallery" if pilot else "test"
    results = {}
    for j, style in enumerate(STYLES):
        items = []
        for split in sections:
            rows = output(root, style, split)
            for row, (c, desc, jp) in zip(rows, bank.rows[split], strict=True):
                assert c == row["char"] and desc == row["ids"]
                row["cp"] = ord(c)
                row["matches"] = []
                row["jp"] = jp
                row["images"]["target"] = gray64(255 - bank.get(j, c)[..., 0])
            items.extend(rows)
        items.extend(examples(root, style, matches))
        results[style] = pack_json(items)
    report = json.loads(read(root / ("assembly-" + main) / "summary.json"))
    vector = json.loads(read(root / ("cubic-" + main) / "summary.json"))
    assert vector["variant"] in ("full", "nudge")
    data = dict(
        images=results,
        raster=report["metrics"],
        vector=vector["stats"],
        n=report["n"],
        main=main,
        variant=vector["variant"],
    )
    write_page(root, "pieces", data, "pieces-pilot" if pilot else "pieces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--pilot", action="store_true")
    run(**vars(parser.parse_args()))

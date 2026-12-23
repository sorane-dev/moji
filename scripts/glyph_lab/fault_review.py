"""Offline inspection of learned alerts and the deliberately edited controls."""

import argparse
import json
from pathlib import Path

import numpy as np
from comparison import read
from damage_data import dataset, storage
from fault_audit import coordinates, frozen, read_omissions
from fault_net import AREA, CELL, labels, peak
from metrics import save_json
from PIL import Image
from prepare import digest

PAGE = 32
EXTENT = 128


def locate(heat, cut):
    direction, y, x = coordinates(heat)
    return [
        {
            "x": int(col * CELL),
            "y": int(row * CELL),
            "add": not bool(d),
            "flagged": bool(score > cut),
            "score": float(score),
        }
        for score, d, row, col in zip(peak(heat), direction, y, x, strict=True)
    ]


def records(root, part, policy, adapted=False):
    rows, data, meta = dataset(root, part)
    gj = part == "gj"
    crossfit = gj and adapted
    folder = root / ("omission" if crossfit else "fault")
    report = read(folder / f"{part}.json")
    if crossfit:
        key = read(folder / "report.json")["primary"]
        cut = 0.0
        file = folder / f"rank-{key}.npz"
        signature = digest(file)
        if report["folds"] != digest(folder / "data.json"):
            raise ValueError("wrong fold assignments")
    else:
        key = policy["winner"]
        cut = policy["validation"][key]["threshold"]
        file = folder / f"{key}-{part}.npz"
        signature = (
            meta["signature"] if gj else digest(storage(root, part) / "dataset.json")
        )
    if report["winner"] != key or report["source"] != signature:
        raise ValueError("wrong audit")
    with np.load(file, allow_pickle=False) as maps:
        a = maps["current" if gj else "positive"]
        b = maps["omitted" if gj else "negative"]
    if gj:
        changed, omission = read_omissions(root, data)
        reference = changed[0]
        truth = labels(data["edited"], reference)
    else:
        reference = data["clean"]
        truth = labels(reference, data["edited"])
    alert = locate(a, cut)
    control = locate(b, cut)
    matched = truth[(np.arange(len(rows)), *coordinates(b if gj else a))] > 0
    area = truth.sum(axis=(1, 2, 3))
    result = []
    for i, (r, first, second) in enumerate(zip(rows, alert, control, strict=True)):
        valid = not gj or i not in omission["clipped"]
        visible = int(area[i]) >= AREA
        if gj:
            item = report["rows"][i]
            if (
                item["id"] != r["id"]
                or first["flagged"] != item[key]["flagged"]
                or valid != item["valid"]
                or bool(matched[i]) != item[key]["omission_localized"]
            ):
                raise ValueError("score does not reproduce GJ ranking")
        result.append(
            {
                "id": r["id"].upper(),
                "first": first,
                "second": second,
                "area": int(area[i]),
                "visible": visible,
                "valid": valid,
                "found": bool(matched[i]),
                "kind": ("cursive" if r.get("cursive") else "regular")
                if gj
                else meta["categories"][i],
                "index": i,
            }
        )
    if (
        not gj
        and sum(r["second"]["flagged"] for r in result)
        != report["scores"][key]["false_positive"]
    ):
        raise ValueError("negative count changed")
    result.sort(key=lambda r: -r["first"]["score"])
    images = (data["edited"], data["ref"], data["warped"], reference)
    return result, images


def render(root, adapted=False):
    folder = root / ("omission/review" if adapted else "fault/review")
    folder.mkdir(parents=True, exist_ok=True)
    plan = frozen(root)
    name = plan["winner"]
    block = {
        "model": name,
        "adapted": adapted,
        "cut": plan["validation"][name]["threshold"],
        "cell": CELL,
        "minimum": AREA,
        "page": PAGE,
    }
    for part in ("gj", "test"):
        rows, images = records(root, part, plan, adapted)
        block[part] = rows
        for i in range(0, len(rows), PAGE):
            strip = np.concatenate([raw[i : i + PAGE] for raw in images], axis=2)
            output = 255 - strip.reshape(-1, 4 * EXTENT)
            Image.fromarray(output).save(
                folder / f"{part}-{i // PAGE}.png", compress_level=4
            )
        print(part, len(rows), sum(r["first"]["flagged"] for r in rows), flush=True)
    template = Path(__file__).with_suffix(".html").read_text()
    code = json.dumps(
        block, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    temporary = folder / "preview.tmp"
    temporary.write_text(template.replace("/*DATA*/{}", code))
    temporary.replace(folder / "index.html")
    save_json(
        folder / "manifest.json",
        {
            "model": name,
            "files": {
                f.name: digest(f)
                for f in sorted(folder.iterdir())
                if f.suffix in (".png", ".html")
            },
        },
    )
    print(folder / "index.html")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--adapted", action="store_true")
    a = p.parse_args()
    render(a.root, a.adapted)

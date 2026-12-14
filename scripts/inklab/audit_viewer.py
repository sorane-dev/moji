"""Re-open the frozen audit impressions and build two browsable proof books.

Use one lazily loaded contact sheet per letter. Include all the test proofs,
also wrong identities and missing branches. Never embed an IPAex font.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from print_data import ORDER, Face
from sources import ROOT, fonts, hash_of
from viewer import gray64, plate, write_page

CAST = [
    "real",
    "bare",
    "stock",
    "placed",
    "transfer",
    "pressure",
    "light",
    "open",
    "traced",
    "field",
    "hint",
    "free",
    "affine",
    "legacy",
    "uniform",
    "fused",
    "intact",
]
TREE = [
    "real",
    "backoff",
    "same",
    "single",
    "inverse",
    "direct",
    "extend",
    "pressure",
    "routed",
    "layer",
    "layer_narrow",
    "net",
]
FEATURES = "iou area_pp rank cross_error merged split lost added lost_counter extra_counter gap_error".split()


def read(path):
    return json.loads(path.read_text())


def picture(out, kind, images):
    return plate(out, kind, gray64(255 - np.hstack(images)))


def cell(metrics, i, what, index):
    record = dict(index=index)

    def get(key):
        var = what + "_" + key
        if var in metrics and np.isfinite(metrics[var][i]):
            return float(metrics[var][i])

    for key in FEATURES:
        v = get(key)
        if v is None:
            continue
        record[key] = round(v, 4) if key in ("iou", "area_pp", "cross_error") else int(v)
    label = get("label")
    if label is not None:
        record["top"] = ORDER[int(label)]
    return record


def collect_cast(root, out, path, name, stats, split):
    from cast_model import pixels, undo
    from score_cast import references

    info = read(path / (name + ".json"))
    assert info["inputs"]["group"] == "test" and info["inputs"]["split"] == split
    metric_file = path / (name + "-scores.npz")
    with np.load(metric_file) as z:
        numbers = {k: z[k] for k in z if k.endswith(tuple("_" + u for u in [*FEATURES, "label"]))}
    allowed = set(stats["chars"])
    rows = info["rows"]
    assert len(rows) - len(allowed) == len(stats.get("aliases", []))
    keep = [j for j, row in enumerate(rows) if row["char"] in allowed]
    with np.load(path / (name + ".npz")) as src:
        images = {k: v[keep] for k, v in src.items()}
    images.update(references(root, name, "test", split, stats["chars"]))
    keys = [k for k in CAST if k in images]
    source = root / "cast-episodes" / ("test-" + split) / (name + ".npz")
    assert hash_of(source) == info["inputs"]["support"]
    with np.load(source) as z:
        shapes = undo(pixels((z["samples"].astype("float32") - 128) / 20.0), z["vertical"])[keep]
    assert np.array_equal(images["stock"], shapes.max(1))
    face = Face(fonts(root)[name])
    cards = []
    for i, j0 in enumerate(keep):
        row = rows[j0]
        tile = [images[k][i] for k in keys]
        writers = []
        for j, ref in enumerate(row["items"]):
            writers.append([ref["char"], ref["formula"], bool(ref["traced"]), len(tile)])
            tile.extend([face.draw(ref["char"]), shapes[i, j]])
        cards.append(
            dict(
                letter=row["char"],
                formula=row["ids"],
                part=split,
                images=picture(out, "cast", tile),
                total=len(tile),
                methods={k: cell(numbers, i, k, t) for t, k in enumerate(keys)},
                count=row["count"],
                writers=writers,
                shift=[round(v, 2) for v in row["clearance"].values()],
            )
        )
    assert "".join(t["letter"] for t in cards) == stats["chars"]
    fc = {}
    for k, digest in info["fonts"].items():
        file = path / "fonts" / name / (k + ".otf")
        assert hash_of(file) == digest
        fc[k] = file.relative_to(root).as_posix()
    return cards, fc


def cast(root, out, splits=("test", "gallery"), limit=None):
    bank = {}
    scores = {}
    groups = {}
    for split in splits:
        path = root / ("cast-test-" + split)
        audit = read(path / "summary.json")
        if split == "test" or not scores:
            groups = audit["groups"]
            scores = {
                k: {
                    "scores": {key: v["all"] for key, v in entry["scores"].items()},
                    **{
                        key: entry[key]
                        for key in [
                            "references",
                            "n",
                            "requested",
                            "mean_per_letter",
                            "max_per_letter",
                            "traced",
                        ]
                    },
                }
                for k, entry in audit["names"].items()
            }
        for name, stats in list(audit["names"].items())[:limit]:
            item = bank.setdefault(name, dict(rows=[], fonts={}))
            rows, fc = collect_cast(root, out, path, name, stats, split)
            item["rows"].extend(rows)
            item["fonts"][split] = fc
            print(name, split, len(rows), flush=True)
    write_page(
        out,
        "cast",
        dict(kind="cast", bank=bank, scores=scores, groups=groups, keys=CAST, catalog=len(ORDER)),
        template="audit",
    )


def compact(plan, units, index, tile, steps):
    # Keep the channels the requested branch really used, even when the
    # selector would also have had easier cases to choose from.
    item = dict(q=plan["recipe"], cells=[], short=plan["policy"] == "inverse")
    if plan["alias"]:
        item["alias"] = plan["alias"]
    if index is not None and steps is not None:
        item["at"] = len(tile)
        tile.append(steps[index])
    for ref in plan["evidence"]:
        idx = ref["slot"]

        def role(r):
            if r:
                return [r["operator"], r["slot"] + 1, r["key"], r["count"], r["examples"]]

        rec = [idx + 1, role(ref["role"]), role(ref["other"]), ref["whole"]]
        if ref["generated"]:
            sub = next(k for k in plan["children"] if k["slot"] == idx)
            p = dict(units[index]["sources"])[idx]
            rec.append(compact(sub["plan"], units, p, tile, steps))
        item["cells"].append(rec)
    return item


def collect_tree(root, out, path, split, cut):
    with np.load(path / (cut + ".npz")) as src:
        numbers = {
            k: src[k]
            for k in src
            if k.endswith(tuple("_" + u for u in [*FEATURES, "ink", "valid", "label"]))
        }
    with np.load(path / "queries.npz") as q:
        cs = dict(q)
    keys = [k for k in TREE if k + "_ink" in numbers]
    fc = {}
    plans = {}
    t = ["gothic", "mincho"].index(cut)
    for key in keys:
        meta = path / (key + ".json")
        if not meta.exists():
            continue
        obj = read(meta)
        file = path / obj[cut]["file"]
        assert hash_of(file) == obj[cut]["sha"]
        fc[key] = file.relative_to(root).as_posix()
        with np.load(path / (key + ".npz")) as z:
            steps = z["stages"][:, t] if key == "backoff" else None
            plans[key] = (
                dict(zip(obj["indices"], zip(obj["plans"], z["index"], strict=True), strict=True)),
                obj["units"],
                steps,
            )
    cards = []
    for i, ch in enumerate(cs["chars"]):
        row = {}
        tile = []
        for key in keys:
            if not numbers[key + "_valid"][i]:
                continue
            row[key] = cell(numbers, i, key, len(tile))
            tile.append(numbers[key + "_ink"][i])
        info = {}
        for key, (bank, units, examples) in plans.items():
            if i in bank:
                plan, x = bank[i]
                info[key] = compact(plan, units, int(x), tile, examples)
        cards.append(
            dict(
                letter=ch,
                formula=cs["ids"][i],
                part=split,
                images=picture(out, "tree", tile),
                total=len(tile),
                methods=row,
                first=cs["first"][i],
                depth=int(cs["depth"][i]),
                plans=info,
                operator=cs["operator"][i],
            )
        )
    return cards, fc


def tree(root, out, paths):
    bank = {}
    scores = {}
    groups = {}
    for split, path in paths.items():
        audit = read(path / "summary.json")
        if split == "test" or not scores:
            groups = dict(n=audit["groups"], contrasts=audit["contrasts"])
            scores = dict(all=audit["combined"], **audit["styles"])
        for cut in audit["styles"]:
            item = bank.setdefault(cut, dict(rows=[], fonts={}))
            rows, fc = collect_tree(root, out, path, split, cut)
            item["rows"].extend(rows)
            item["fonts"][split] = fc
            print(cut, split, len(rows), flush=True)
    write_page(
        out,
        "tree",
        dict(kind="tree", bank=bank, scores=scores, groups=groups, keys=TREE, catalog=len(ORDER)),
        template="audit",
    )


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("kind", choices=["cast", "tree"])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path)
    ap.add_argument(
        "--smoke", type=Path, help="alternative tree test proofs, or cast gallery subset"
    )
    a = ap.parse_args()
    if a.smoke and not a.out:
        ap.error("--smoke needs a separate --out")
    r = a.root.absolute()
    out = (a.out or a.root).absolute()
    out.mkdir(parents=True, exist_ok=True)
    if a.kind == "cast":
        if a.smoke:
            cast(r, out, ("gallery",), 3)
        else:
            cast(r, out)
    else:
        paths = (
            {"test": a.smoke.absolute()}
            if a.smoke
            else {k: r / ("tree-" + k) for k in ["test", "gallery"]}
        )
        tree(r, out, paths)

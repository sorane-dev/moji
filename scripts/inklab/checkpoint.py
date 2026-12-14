"""Collect compact, rerunnable numerical results, excluding all raw specimens."""

import argparse
import json
from pathlib import Path

from sources import ROOT, hash_of


def select(d, keys):
    return {k: d[k] for k in keys if k in d}


def collect(root):
    refs = {}

    def take(name):
        path = root / (name + ".json")
        refs[name] = hash_of(path)
        return json.loads(path.read_text())

    fit = take("fit/bench")["stats"]
    cast = take("cast-test-test/summary")
    tree = take("tree-test/summary")
    atlas = take("atlas-test/summary")
    scribe = take("scribe-test/summary")
    modes = take("modes-test/summary")
    holdout = take("holdout-test/summary")
    for k in ("split", "seed", "source_key", "classes", "per_class", "steps"):
        assert scribe[k] == modes[k]
    columns = take("column-test/summary")
    result = dict(
        schema=1,
        reconstruction=fit,
        tree=dict(
            total=tree["total"],
            groups=tree["groups"],
            backoff={k: v["backoff"] for k, v in tree["combined"].items()},
            contrasts=tree["contrasts"],
        ),
        kana=atlas,
        scribe=scribe,
        planned=modes,
        few=holdout,
    )
    results = {}
    for family, record in cast["groups"].items():
        useful = [
            "pressure_minus_legacy",
            "pressure_minus_stock",
            "pressure_minus_bare",
            "pressure_minus_intact",
            "transfer_minus_stock",
            "open_minus_stock",
        ]
        results[family] = select(
            record, ("n", "denominator", "unit", "units", "names", "families", "scores")
        ) | dict(differences=select(record["differences"], useful))
    results["faces"] = {
        k: select(v, ["n", "requested", "references", "max_per_letter", "traced", "aliases"])
        for k, v in cast["names"].items()
    }
    result["cast"] = results
    result["column"] = {}
    for length, group in columns["metrics"].items():
        methods = {}
        for k, r in select(
            group["methods"], ("real", "solo", "planned", "strong", "lucid", "calm")
        ).items():
            keys = ("full", "tiles", "bridge", "joint", "haze", "specks", "halftone")
            methods[k] = select(r, keys)
        contrast = select(group["differences"], ["lucid_minus_strong", "calm_minus_lucid"])
        result["column"][length] = select(group, ["n", "pages"]) | dict(
            methods=methods,
            paired={
                k: select(v, ["full", "tiles", "bridge", "joint"]) for k, v in contrast.items()
            },
        )
    book = take("spelling/test-counts")
    result["spelling"] = {}
    for method, v in book.items():
        result["spelling"][method] = select(v, ["n", "pages", "books", "paired"]) | dict(
            scores={
                k: select(b, ["bits", "top1", "macro", "book_mean", "books"])
                for k, b in select(
                    v["scores"],
                    ["spelling", "neighbor", "shuffle", "book", "book_neighbor", "book_shuffle"],
                ).items()
            }
        )
    result["jibo_data"] = take("jibo/control")
    result["jibo_counts"] = take("jibo/groups")["splits"]
    result["weights"] = {}
    for name in ["tree", "cast", "modes", "scribe", "column-ink", "jibo-reader", "spelling-model"]:
        p = root / name / "model.safetensors"
        c = take(name + "/config")
        result["weights"][name] = select(c, ["selected", "steps", "seed", "parameters"]) | dict(
            sha256=hash_of(p)
        )
    result["inputs_sha256"] = refs
    return result


def export(root, out):
    doc = collect(root)
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    print(out, out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/results.json"))
    export(**vars(p.parse_args()))

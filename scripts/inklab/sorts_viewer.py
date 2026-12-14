"""One display case per distinct text, jibo and relative length in the old type test."""

import argparse
from base64 import b64encode
import json
from pathlib import Path

import numpy as np
from sorts import Fount
from sorts_data import ROOT, REV, data
from sorts_font import proof
from sorts_score import baseline
from viewer import gray64, write_page


def font_demo(root):
    folder = root / "lot-proof"
    font = (folder / "InkLabSorts.ttf").read_bytes()
    tags = json.loads((folder / "recipe.json").read_text())
    output = []
    for word in ["はかり", "には", "人の"]:
        group = [v for v in tags["blocks"] if v["text"] == word]
        assert len(group) == 2
        out = []
        for r in [None, *group]:
            field = proof(font, word, 120, bool(r), r["set"] if r else "")
            out.append(
                dict(
                    img=gray64(255 - field),
                    caption="単字" if not r else r["jibo"],
                    feature="off" if not r else r["set"] or "dlig",
                    em=field.shape[0] // 120,
                )
            )
        output.append(dict(word=word, choices=out))
    return dict(embedded=b64encode(font).decode("ascii"), examples=output)


def gather(root):
    book = Fount(root / "sorts")
    test = root / "sorts-test"
    press = root / "sorts-proof-test"
    index = {p["id"]: p for p in json.loads((root / "sorts-flex/index.json").read_text())}
    summary = json.loads((test / "summary.json").read_text())
    scores = json.loads((press / "summary.json").read_text())
    choices = json.loads((root / "sorts/choices.json").read_text())["test"]
    rows = []
    methods = ["real", "type", "blur", *summary["methods"]]
    fields = methods + ["input64", "input24", "common", "common64"]
    single, _, uid, _ = data(root, 1, "train", True)
    byid = {int(v): i for i, v in enumerate(uid)}
    for n in (2, 3):
        real, y, ix, h = data(root, n, "test", True)
        with np.load(test / f"{n}-audit.npz") as z:
            a = dict(z)
        with np.load(press / f"{n}-audit.npz") as z:
            pr = dict(z)
        assert np.array_equal(ix, a["idx"]) and np.array_equal(y, pr["y"])
        groups = np.column_stack((y, a["b"]))
        _, first, counts = np.unique(groups, axis=0, return_counts=True, return_index=True)
        samples = dict(real=real[first], blur=baseline(book.plan(y[first], a["b"][first])))
        samples["type"] = np.stack(
            [np.vstack([single[byid[int(v)]] for v in row]) for row in a["single"][first]]
        )
        for m in summary["methods"]:
            with np.load(test / f"{n}-{m}.npz") as z:
                intended = a["auto"] if m == "auto" else y
                assert np.array_equal(intended, z["y"].reshape(y.shape))
                samples[m] = z["ink"].reshape(len(y), 64 * n, 64)[first]
        assert np.array_equal(pr["input_ink"][first], samples["joint"])
        for m in fields[len(methods) :]:
            samples[m] = pr[m + "_ink"][first]
        for pos, i in enumerate(first):
            word, parent = book.decode(y[i])
            info = index[int(ix[i])]
            assert word == info["char"] and parent == info["jibo"]
            alt = book.decode(a["auto"][i])[1]
            measure = {}
            for m in fields:
                expected = a["auto"][i] if m == "auto" else y[i]
                top = (a if m in methods else pr)[m + "_top"][i]
                read, choice = book.decode(top)
                bridge = a[m + "_line"][i, :, 0] if m in methods else pr[m + "_bridge"][i]
                measure[m] = [read, choice, [int(v) for v in bridge], bool((expected == top).all())]
            row = dict(
                text=word,
                parent=parent,
                extent=int(a["b"][i] + n - 2),
                auto=alt,
                height=int(h[i]),
                proposed=int(a["extent"][i] + n - 2),
                num=int(counts[pos]),
                seed=int(a["seed"][i]),
                source=info["url"],
                img=gray64(255 - np.hstack([samples[m][pos] for m in fields])),
                scores=measure,
                source_id=int(ix[i]),
                type_ids=[index[int(k)]["url"] for k in a["single"][i]],
            )
            rows.append(row)
    rows.sort(key=lambda p: (p["text"], p["parent"], p["source_id"]))
    assert len({row["text"] for row in rows}) == summary["all"]["joint"]["full"]["count"]
    return dict(
        rows=rows,
        fields=fields,
        stats=summary["all"],
        proof=scores["all"],
        choices=choices,
        demo=font_demo(root),
        url="https://raw.githubusercontent.com/nakamura196/codh-mirror/" + REV + "/soan/",
    )


def build(root):
    write_page(root, "sorts", gather(root))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    build(**vars(p.parse_args()))

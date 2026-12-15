"""Link the browser results to the original print bank and independent audit."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from kana_data import QUERY
from kana_rules import groups
from panel_context import PLATES, read_json, write
from ribbon_pack import OUT
from ribbon_results import short
from sources import ROOT, hash_of


def reduction(a, b, names):
    block = groups(names)
    delta = np.array([b[n]["metrics"]["iou"] - a[n]["metrics"]["iou"] for n in names])
    each = np.array([delta[i].mean() for i in block])
    rng = np.random.default_rng(312)
    draws = rng.choice(each, (10000, len(each))).mean(axis=1)
    return dict(
        better=int((delta > 0).sum()),
        families=len(block),
        equal_weight=float(each.mean()),
        interval=np.quantile(draws, [0.025, 0.975]).tolist(),
    )


def gather(root):
    folder = root / OUT
    pen = root / "ribbons"
    session = read_json(folder / "session.json")
    proof = read_json(root / "proof-bank/ui.json")
    assert session["page"] == hash_of(folder / "mixture.html")
    assert proof["page"] == hash_of(root / "proof-bank/syllables.html")
    rolls = {}
    readers = {}
    for name in ("mixture", "student"):
        weights = hash_of(pen / (name + ".npz"))

        def meta(suffix, name=name):
            return read_json(pen / (name + suffix + ".json"))

        config = meta("")
        trials = meta("-trials")
        runtime = meta("-runtime")
        assert weights == config["sha"] == trials["sha"] == runtime["source"]
        assert runtime["sha"] == hash_of(pen / (name + "-runtime.npz"))
        assert config["plates"] == trials["data"] == hash_of(root / "kana/ink.npy")
        data = folder / (name + ".json")
        rule = read_json(data)
        readers[name] = dict(
            model=weights,
            compiled=hash_of(data),
            revision=rule["revision"],
            matrix=[len(rule["q"]), len(rule["stats"]), len(rule["r"])],
            task=trials["scores"]["test"]["mean"]["search"]["learned"],
            agreement={
                k: {n: v for n, v in p.items() if n != "first"}
                for k, p in runtime["report"].items()
            },
        )
        if name == "student":
            assert config["base"] == readers["mixture"]["model"]
    raw = readers["mixture"]["agreement"]
    assert not any(v["mismatch"] for v in raw.values())

    def batches(slug):
        path = folder / slug / "proof.json"
        rolls[slug] = hash_of(path)
        report = read_json(path)
        if slug != "student-trial" and not slug.endswith("-old"):
            assert session["page"] == report["html"]
        assert report["letters"] == QUERY
        for face, v in report["cases"].items():
            data = v["info"]
            assert hash_of(folder / slug / (face + ".otf")) == data["sha"]
            assert data["glyphs"] == 374 and data["error"] < 1e-6
        return report["cases"]

    sections = {}
    for suffix in ("", "-fresh"):
        old = batches("mixture" + suffix + "-old")
        main = batches("mixture" + suffix)
        models = dict(old=old, main=main)
        for task in ("display", "book", "fine"):
            models[task] = batches("mixture" + suffix + "-" + task)
        assert all(old.keys() == model.keys() for model in models.values())
        if not suffix:
            models["student"] = batches("student-trial")
        for part in dict.fromkeys(v["part"] for v in main.values()):
            names = [k for k, row in main.items() if row["part"] == part]
            prior = (
                root / ("proof-" + part) if part in ["fresh", "extra"] else root
            ) / "proof-bank"
            previous = read_json(prior / (part + ".json"))["results"]
            for name in names:
                assert old[name]["info"]["sha"] == hash_of(prior / (name + ".otf"))
                for task in ("display", "book", "fine"):
                    assert main[name]["summary"] == models[task][name]["summary"]
            data = {}
            for algo, x in models.items():
                entries = [x[n] for n in names]
                cards = [v["info"] for v in entries]
                fields = entries[0]["metrics"].keys()
                records = [r for v in entries for r in v["summary"]]
                row = dict(
                    flags=[sum(v[j] for v in records) for j in (3, 4)],
                    measures={
                        k: float(np.mean([v["metrics"][k] for v in entries])) for k in fields
                    },
                    time=float(np.median([v["seconds"] for v in entries])),
                    hash={n: x[n]["info"]["sha"] for n in names},
                    iou=[x[n]["metrics"]["iou"] for n in names],
                    cropped=sum(len(c["raster"]) for c in cards),
                    commands=sum(c["coords"] for c in cards),
                    maximum=max(c["error"] for c in cards),
                    substitutions=sum(c["substitutions"] for c in cards),
                    family=reduction(old, x, names),
                )
                if algo in ("main", "book", "fine", "display"):
                    row["full"] = [
                        sum(len(v["full"][str(s)]) for v in cards) for s in (128, 96, 64)
                    ]
                    screen = {"main": "128", "book": "96", "display": "128", "fine": "64"}[algo]
                    row["remaining"] = {n: x[n]["info"]["full"][screen] for n in names}
                if algo == "old":
                    for source, base in (
                        ("full", "raw"),
                        ("press", "book"),
                        ("small", "fine"),
                        ("large", "display"),
                    ):
                        row[source] = np.sum(
                            [previous[base][n]["unclipped"][:3] for n in names], axis=0
                        ).tolist()
                data[algo] = row
                print(
                    part,
                    algo,
                    len(names),
                    round(row["measures"]["iou"], 6),
                    row.get("full"),
                    row.get("press"),
                    row["cropped"],
                    row["flags"],
                    flush=True,
                )
            sections[part] = dict(
                faces=names, plate=PLATES["kana" if suffix else "both"], results=data
            )
    assert sum(len(t["faces"]) for t in sections.values()) == 38
    return short(
        dict(
            base=proof["page"],
            session=session,
            readers=readers,
            files=rolls,
            glyphs=374,
            tested=369,
            letters=QUERY,
            sections=sections,
        )
    )


def check(root, take):
    file = take(OUT + "/delivery")
    assert file == gather(root)
    return dict(
        page=file["session"]["page"],
        base=file["base"],
        readers=file["readers"],
        sets={
            k: {
                a: {t: x[t] for t in ("measures", "full", "family", "cropped") if t in x}
                for a, x in p["results"].items()
            }
            for k, p in file["sections"].items()
        },
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    root = p.parse_args().root
    write(root / OUT / "delivery.json", gather(root))

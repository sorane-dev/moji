"""Account separately for the development panels and the new letter sets."""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

import numpy as np

from kana_data import QUERY, family
from panel_context import PLATES, read_json, write
from ribbon_external import CODES, evaluate
from ribbon_pack import OUT
from ribbon_results import short
from ribbon_transfer import DESIGNS
from sources import ROOT, hash_of, HERE


def group(name):
    for key, starts in {
        "MPLUS": ("MPLUS",),
        "Motoya": ("Kosugi",),
        "Shibuya": ("Shizuru", "PaletteMosaic"),
        "Sawarabi": ("Sawarabi",),
    }.items():
        if name.startswith(starts):
            return key
    return family(name)


def reduction(values):
    a = np.array([r["published"] for r in values])
    delta = a[:, 1] - a[:, 0]
    blocks = np.array([r["family"] for r in values])
    groups = np.unique(blocks)
    d = np.array([delta[blocks == k].mean() for k in groups])
    rng = np.random.default_rng(135)
    ci = np.quantile(rng.choice(d, size=(10000, len(d))).mean(axis=1), [0.025, 0.975])
    return dict(
        n=len(values),
        families=len(groups),
        familyDelta=float(d.mean()),
        interval=ci.tolist(),
        published=a.mean(0).tolist(),
        delta=float(delta.mean()),
        minimum=float(delta.min()),
        maximum=float(delta.max()),
        changed=sum(t["selected"] != "main" for t in values),
        won=int(np.sum(delta > 0)),
        lost=int(np.sum(delta < 0)),
        medianSeconds=float(np.median([t["time"] for t in values])),
        validation=np.mean([t["inside"] for t in values], axis=0).tolist(),
        predictions=np.mean([t["query"] for t in values], axis=0).tolist(),
        errors=np.sum([t["mismatch"] for t in values], axis=0).tolist(),
        otherMetrics=np.mean([t["otherMetrics"] for t in values], axis=0).tolist(),
    )


def verify_sizes(root, rows):
    d = root / OUT
    out = {}
    for role in ("other", "related"):
        masks = []
        links = {}
        for record in rows:
            if record["part"] != role:
                continue
            name = record["name"]
            src = d / "proof64" / (name + ".json")
            trial = read_json(src)
            assert trial["source"] == record["decisions"]
            links[name] = hash_of(src)
            selected = record["selected"]
            details = trial["results"]
            for key, v in details.items():
                assert hash_of(d / "proof64" / (name + "-" + key + ".otf")) == v["sha"]
                assert v["error"] < 1e-6 and v["glyphs"] == 374
            masks.append([details[k]["full"] for k in ("main", selected)])
        out[role] = dict(hash=links, full=np.sum(masks, axis=0).tolist())
    return out


def summarize(root):
    folder = root / OUT
    page = folder / "coach.html"
    digest = hash_of(page)
    base = read_json(folder / "session.json")["page"]
    ui = read_json(folder / "coaching.json")
    assert digest == ui["page"]
    source = read_json(folder / "outside-before/trial.json")
    bank = read_json(folder / "delivery.json")["sections"]
    assert len(source) == 18
    for sub, entries in CODES.items():
        for f, h in entries.items():
            assert hash_of(root / "sources/transfer" / sub / f) == h
    assert sum("error-text" in v for v in source.values()) == 1
    rows = []
    parts = Counter()
    omissions = Counter()
    covered = Counter()
    checks = 0
    coordinates = 0
    extra = ("area_pp", "counter_pp", "center", "combined")
    for sub in ("folds-4", "outer-4"):
        for path in sorted((folder / sub).glob("*.json")):
            entry = read_json(path)
            name = entry["face"]
            assert path.stem == name and entry["folds"] == 4
            assert entry["options"] == DESIGNS and entry["page"] == base
            how = evaluate(entry["support"])
            sample = [v for v in entry["support"] if "scores" in v]
            assert sorted(v["c"] for v in entry["support"]) == sorted(PLATES["kana"])
            assert "".join(v["c"] for v in entry["test"]) == QUERY
            assert not set(QUERY) & set(entry["plate"])
            independent = [v for v in entry["test"] if "scores" in v]
            for tag in ["support", "test"]:
                for e in entry[tag]:
                    if "scores" not in e:
                        omissions[tag + " " + name + " " + e["c"]] += 1
            mainpath = folder / "adapted" / path.name
            row = read_json(mainpath)
            role = row["part"]
            if sub == "outer-4":
                assert role in ("other", "related")
                assert row["old"] == source[name].get("sha")
            else:
                anchor = bank[role]["results"]["main"]["hash"][name]
                assert row["old"] == anchor
            parts[role] += 1
            assert row["source"] == hash_of(path) and row["page"] == digest
            policy = row["policy"]
            selected = how["chosen"]
            assert policy["best"] == selected and policy["max"] < 1e-8
            assert np.allclose(np.array(policy["table"])[:, 0], how["gain"], atol=1e-10, rtol=0)
            assert np.allclose(np.array(policy["table"])[:, 1], how["se"], atol=1e-10, rtol=0)
            key = policy["tag"]
            assert list(DESIGNS)[selected] == key
            versions = [row["original"], row["candidate"]]
            for version, kind in zip(
                versions, ("main", "fit" if selected != 1 else "main"), strict=True
            ):
                loc = mainpath.parent / (name + "-" + kind + ".otf")
                assert version["sha"] == hash_of(loc)
                assert version["glyphs"] == 374 and version["error"] < 1e-6
            if row["old"]:
                assert versions[0]["sha"] == row["old"]
                checks += 1
            else:
                assert versions[0]["recovered"] and versions[0]["sha"] == ui["controls"]["sha"]
            for version in versions[: 1 + int(selected != 1)]:
                coordinates += version["coordinates"]
                covered["fonts"] += 1

            def measured(entries):
                a = np.array([v["scores"] for v in entries])
                return a.mean(0)[[1, how["raw"], selected], 1].tolist()

            rows.append(
                dict(
                    part=role,
                    name=name,
                    family=group(name),
                    validated=len(sample),
                    queryCount=len(independent),
                    previous=row["old"],
                    decisions=hash_of(mainpath),
                    selected=key,
                    time=policy["seconds"],
                    raw=list(DESIGNS)[how["raw"]],
                    gain=how["gain"][selected],
                    penalty=how["se"][selected],
                    inside=measured(sample),
                    query=measured(independent),
                    published=[v["metrics"]["iou"] for v in versions],
                    otherMetrics=[[v["metrics"][k] for k in extra] for v in versions],
                    mismatch=[v["full"] for v in versions],
                    repairs=versions[0]["recovered"],
                    hash=[v["sha"] for v in versions],
                )
            )
    assert parts == dict(val=2, test=13, final=2, extra=9, fresh=12, other=16, related=2)
    assert checks == 55
    summaries = {k: reduction([r for r in rows if r["part"] == k]) for k in sorted(parts)}
    summaries["development"] = reduction([r for r in rows if r["part"] not in ("other", "related")])
    for k, v in summaries.items():
        print(
            k,
            v["n"],
            v["families"],
            "changed",
            v["changed"],
            v["won"],
            v["lost"],
            np.round([*v["published"], v["familyDelta"], *v["interval"]], 5),
            flush=True,
        )
    print(covered, checks, coordinates, omissions, flush=True)
    return short(
        dict(
            sizes=verify_sizes(root, rows),
            original=base,
            page=digest,
            proof=hash_of(folder / "coaching.json"),
            policy=DESIGNS,
            letters=QUERY,
            replay=checks,
            written=covered["fonts"],
            coordinates=coordinates,
            input=hash_of(HERE / "kana-transfer.json"),
            rows=rows,
            summaries=summaries,
            missing=dict(omissions),
            fields=list(extra),
            scoreOrder=["main", "mean", "penalized"],
            otfOrder=["main", "penalized"],
        )
    )


def record(root, take):
    data = take(OUT + "/adaptation")
    assert data == summarize(root)
    return {k: v for k, v in data.items() if k != "rows"}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    root = p.parse_args().root
    write(root / OUT / "adaptation.json", summarize(root))

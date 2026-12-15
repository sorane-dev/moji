"""Compare finished and rounded editor output on the additional BIZ UD cuts.

Three ranks per face and role, sorted by improvement over the transfer
pen. No decision about the display set depends on a visual inspection.
"""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import subprocess
import json
import numpy as np

from sources import ROOT, HERE, hash_of
from tip_compare import Cast, match
from tip_editor_score import samples
from tip_practice_eval import compare, measurements, new_targets
from tip_web import OUT, brief
from tip_wide import FONTS


METHODS = ("source", "transfer", "practice")
PERCENT = (10, 50, 90)
TITLES = ["BIZ UD明朝 標準", "BIZ UDゴシック 標準", "BIZ UD明朝 太字", "BIZ UDゴシック 太字"]


def read(folder, name, group="outputs"):
    path = folder / group / (name + ".jsonl")
    facts = json.loads(path.with_suffix(".json").read_text())
    assert hash_of(path) == facts["sha"]
    bank = {}
    with path.open() as f:
        for line in f:
            c, rows = json.loads(line)
            for k, *entry in rows:
                assert (ord(c), k) not in bank
                bank[ord(c), k] = entry
    assert len(bank) == facts["n"]
    return bank, facts


def audit(root, source, family, wide):
    folder = root / "nibs/practice"
    name, sans = FONTS[family]
    bank, facts = read(folder, name)
    before_fit, check = read(folder, name, "before")
    assert facts["models"] == check["models"]
    assert facts["models"][2] == source.info["sha"]
    label, g, targets, _, _ = new_targets(root, name)
    ids = source.select(6, sans)
    src, ref, _ = match(source.tags[ids], source.feat[ids], label, g)
    ids = ids[src]
    selected = wide["tags"][:, 1] == family
    tags = wide["tags"][selected]
    assert np.array_equal(tags[:, 3], ids) and np.array_equal(tags[:, 0], label[ref, 0])
    actual = []
    curves = []
    reasons = []
    for i in ids:
        cp, _, _, layer, _, k = source.tags[i]
        role, anchor, before, (a, act), (b, move), pred = bank[cp, layer]
        assert k == role and np.linalg.norm(anchor - source.feat[i, :2]) < 0.0001
        raw = before_fit[cp, layer][0]
        if move not in {"aimed", "redrawn"}:
            assert pred == raw
        actual.append(raw)
        curves.append([samples(path, anchor, role) for path in [before, a, b]])
        reasons.append([act, move])
    reasons = np.array(reasons)
    err = np.abs(wide["code"][selected] - np.array(actual))
    trace = dict(
        face=name,
        model=facts["models"][1],
        transfer=facts["models"][0],
        maxCodeError=float(err.max()),
        meanCodeError=float(err.mean()),
        attempts=[dict(Counter(x.tolist())) for x in reasons.T],
    )
    p = np.asarray(curves)
    fields = []
    for rounding in range(2):
        by_method = {
            key: measurements(
                p[:, j, rounding], source.feat[ids], targets[ref], g[ref], source.kind[ids]
            )
            for j, key in enumerate(METHODS)
        }
        fields.append(by_method)
    for tag, values in zip(("curve", "rounded"), fields):
        trace[tag] = compare(tags, values)
    scores = np.stack([fields[1][k][:, 0] for k in METHODS], 1)
    detail = np.column_stack([fields[1][k][:, 6] for k in METHODS] + [fields[1]["practice"][:, 7]])
    gap = scores[:, 1] - scores[:, 2]
    cards = []
    for k in range(4):
        idx = np.flatnonzero(tags[:, 2] == k)
        order = idx[np.argsort(gap[idx], kind="stable")]
        for q in PERCENT:
            rank = round((len(idx) - 1) * q / 100)
            i = order[rank]
            u = ids[i]
            cards.append(
                dict(
                    c=chr(int(tags[i, 0])),
                    face=name,
                    font=TITLES[family],
                    role=k,
                    layer=int(source.tags[u, 3]),
                    part=int(label[ref[i], 1]),
                    cut=g[ref[i]].tolist(),
                    rank=rank + 1,
                    total=len(idx),
                    quantile=q,
                    scores=scores[i].round(5).tolist(),
                    detail=detail[i].round(5).tolist(),
                    previous=str(reasons[i, 0]),
                    current=str(reasons[i, 1]),
                )
            )
    print(
        name,
        len(ids),
        round(err.max(), 6),
        [round(trace["rounded"][k]["mean"], 4) for k in METHODS],
        flush=True,
    )
    return cards, trace, tags, fields


def assemble(o):
    folder = o.root / "nibs/practice"
    base = o.root / "nibs/wide"
    source = Cast(base)
    with np.load(folder / "wide.npz") as f:
        wide = dict(f)
    traces = {}
    cards = []
    data, features = [], []
    for j in range(4):
        name = FONTS[j][0]
        chunk, h, tag, points = audit(o.root, source, j, wide)
        cards.extend(chunk)
        traces[name] = h
        data.append(tag)
        features.append(points)
    summary = {}
    tags = np.vstack(data)
    for j, key in enumerate(("curve", "rounded")):
        values = {method: np.vstack([v[j][method] for v in features]) for method in METHODS}
        summary[key] = compare(tags, values, True)
        print(
            key,
            [round(summary[key][k]["mean"], 4) for k in METHODS],
            summary[key]["gain95"]["mean"],
        )
    assert len(tags) == 48674
    old = json.loads((folder / "final.json").read_text())
    with np.load(folder / "held.npz") as a, np.load(folder / "final.npz") as b:
        assert np.array_equal(a["tags"][:, :4], b["tags"][:, [1, 0, 3, 4]])
        error = np.abs(a["code"] - b["prediction"])
        summary["earlier"] = dict(
            n=len(error),
            maxCodeError=float(error.max()),
            meanCodeError=float(error.mean()),
            scores=old["scores"],
            actions=old["actions"],
        )
    summary["faces"] = traces
    assert all(h["maxCodeError"] < 0.01 for h in traces.values())
    assert summary["earlier"]["maxCodeError"] < 0.01
    out = folder / "editor.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    models = {tuple([h["transfer"], h["model"]]) for h in traces.values()}
    assert len(models) == 1 and old["model"] == next(iter(models))[1]
    figures = folder / "figures.json"
    need = {d["c"] for d in cards}
    stubs = {}
    with (base / "nibs/atlas.jsonl").open() as stream:
        for line in stream:
            if json.loads(line[: line.find(",")][1:]) in need:
                c, raw = json.loads(line)
                stubs[c] = raw
    assert need == set(stubs)
    figures.write_text(brief(dict(records=cards, profiles=next(iter(models)), sources=stubs)))
    subprocess.run(
        [o.node, str(HERE / "tip_reference_cuts.mjs"), str(o.page), str(base), str(figures)],
        check=True,
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--node", default="node")
    assemble(p.parse_args())

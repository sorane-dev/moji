"""Inspect an unfiltered cross of requested forms, methods and random seeds."""

from pathlib import Path
import argparse

import numpy as np

from archive import records, gather
from archive_viewer import strip, origin
from jibo_data import read
from jibo_bank import Forms
from jibo_proofs import folder, load
from jibo_records import open_set
from score_kuzu import expand
from sources import ROOT
from viewer import write_page

TITLE = {
    "plain": "翻刻のみ",
    "retag": "以前の配置に分類を付ける",
    "prefer": "分類が混じらない配置を優先",
    "regroup": "分類内の配置を使う",
    "average": "分類の平均だけ",
    "token": "分類を学習、配置なし",
    "without": "学習後、分類の指定を抜く",
    "full": "分類の学習と配置を併用",
    "token_old": "分類の学習と以前の配置",
    "token_mean": "分類の学習と平均配置",
    "pure_chart": "配置の拡大だけ",
}


def build(root, split, results, out):
    src = results or folder(root, split)
    target = out or root
    target.mkdir(exist_ok=True, parents=True)
    report = read(src / "summary.json")
    forms = Forms(root)
    meta, panels = load(root, forms, split, src)
    assert report["methods"] == meta and report["split"] == split
    b = read(root / "modes/config.json")
    ref = report["metrics"]
    control = read(root / "jibo/control.json")
    info = next(iter(meta.values()))
    sample = next(iter(panels.values()))
    labels = sample["variant"]
    each = info["each"]
    count = len(labels) // each
    assert count == len(forms.entries) or info["limit"] > 0
    db, shards, raw, _, _ = records(root)
    d, _ = open_set(root, split, False)
    train, _ = open_set(root, "train", False)
    with np.load(src / "sample.npz") as z:
        real = z["records"]
        low = z["variants"]
    data = []

    def originals(ix):
        if not len(ix):
            return None
        return dict(
            image=strip(gather(root, False, shards, ix)), where=[origin(db, raw[i]) for i in ix]
        )

    # Gather real examples through one batch, without loading training images
    # into memory in the browser. Display unselected examples in seeded order.
    items = labels[::each]
    for i, v in enumerate(items):
        truth = forms.item(v)
        rng = np.random.default_rng(874677 + int(v))
        seen = train["ids"][train["y"][:, 0] == v]
        a = rng.choice(seen, 4, replace=False)
        target_ids = real[low == v]
        if not len(target_ids):
            eligible = d["ids"][d["y"][:, 0] == v]
            target_ids = rng.choice(eligible, min(4, len(eligible)), replace=False)
        data.append(
            dict(
                truth,
                v=int(v),
                eligible=int(v) in report["eligible"],
                layouts=len(forms.leaves[v]),
                original=originals(target_ids[:4]),
                trainref=originals(a),
                seeds=sample["seeds"][i * each : (i + 1) * each].tolist(),
                treatments={},
            )
        )
    if "regroup" in panels:
        m = panels["regroup"]["global_mode"]
        panels["pure_chart"] = dict(
            ink=expand(forms.avg[m]), mode=panels["regroup"]["mode"], global_mode=m
        )
    for method, panel in panels.items():
        with np.load(src / (method + "-read.npz")) as z:
            rx = dict(z)
        assert np.array_equal(rx["y"], labels)
        if report["neighbors"]:
            with np.load(src / (method + "-nearest.npz")) as z:
                near = dict(z)
            assert np.array_equal(near["y"], labels)
            images = gather(root, False, shards, near["winners"])
        for i, item in enumerate(data):
            q = slice(i * each, (i + 1) * each)
            cond = panel["global_mode"][q]
            row = dict(
                image=strip(panel["ink"][q]),
                pred=rx["pred"][q].tolist(),
                given=rx["given"][q].tolist(),
                transcript="".join(chr(b["classes"][a - 1]) for a in rx["coarse"][q]),
                k=(panel["mode"][q] + 1).tolist(),
                score=ref[method]["scores"]["form"][i],
            )
            if (cond >= 0).all():
                policy = "pure" if method == "pure_chart" else meta[method]["spec"]["layout"]
                row["plan"] = strip(expand(forms.plates(policy)[cond]))
            if report["neighbors"]:
                row["trainImages"] = strip(images[q])
                row["iou"] = np.round(near["top"][q].astype(float), 4).tolist()
                row["trainIndex"] = [
                    [db["pages"][raw[t, 0]]["id"], int(raw[t, 1])] for t in near["winners"][q]
                ]
            item["treatments"][method] = row
    stats = {
        k: dict(
            primary=a["primary"],
            rare=a["rare"],
            current=a["current"],
            variant=a["variant"],
            pairs=a["pairs"]["overall"],
            repeated=a["pairs"]["repeated_base"],
        )
        for k, a in ref.items()
    }
    comparison = report["comparisons"]
    metrics = dict(
        each=each,
        steps=info["steps"],
        guide=info["guide"],
        eligible=len(report["eligible"]),
        sounds=report["sounds"],
        split=split,
        all_real=report.get("all_real"),
        stamp=report["readers"],
        summary=stats,
        comparison=comparison,
        controls=control,
    )
    demo = (target / "jibo-demo/InkLabJibo.ttf").exists()
    page = dict(
        pilot=bool(info["limit"]),
        entries=data,
        catalog=forms.entries,
        metrics=metrics,
        methods=TITLE,
        books=b["train_books"],
        demo=demo,
        license=forms.catalog["credit"],
    )
    write_page(target, "jibo", page)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="test")
    p.add_argument("--results", type=Path)
    p.add_argument("--out", type=Path)
    build(**vars(p.parse_args()))

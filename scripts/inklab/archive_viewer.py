"""Write an offline, uncurated comparison of real and generated examples."""

from pathlib import Path
from base64 import b64encode
from io import BytesIO
import argparse
import json

import numpy as np
from PIL import Image

from archive import ROOT, A, B, PAGE, X, H, dataset, records, gather
from modes import Bank
from score_kuzu import expand, char_kind
from score_rare import gather_signals
from viewer import read, write_page
from metrics import interval


def strip(images):
    # Keep full 8-bit images in eval archives. Indexed thumbnails use 16 grays.
    a = np.hstack(images)
    m = Image.fromarray((15 - np.minimum(15, (a.astype(np.int16) + 8) // 17)).astype(np.uint8))
    m.putpalette([j for j in range(0, 256, 17) for _ in range(3)])
    buf = BytesIO()
    m.save(buf, format="PNG", bits=4, compress_level=5)
    return b64encode(buf.getvalue()).decode()


def origin(db, row):
    data = db["pages"][row[PAGE]]
    return dict(
        page=data["id"],
        book=data["book"],
        n=int(row[A]),
        m=int(row[B]),
        box=list(map(int, row[X : H + 1])),
    )


def same_case(a, b):
    for name in ["codes", "real_idx"]:
        assert np.array_equal(a[name], b[name])


def rows_of(images, n):
    return images.reshape(-1, n, 64, 64)


def confidence(base, other, n):
    a = base.reshape(-1, n).mean(1)
    b = other.reshape(-1, n).mean(1)
    return dict(
        mean=float((b - a).mean()),
        ci95=interval(b - a),
        wins=int((b > a).sum()),
        losses=int((a > b).sum()),
    )


def build(root, rare=False, holdout=False):
    if holdout:
        rare = True
    work = root / ("holdout-test" if holdout else "rare-test" if rare else "modes-test")
    info = json.loads(read(work / "summary.json"))
    audit = dict(np.load(work / "audit.npz"))
    n = info["per_class"]
    cp = audit["codes"]
    all_codes = json.loads(
        read(
            root
            / ("holdout-reader" if holdout else "kuzu-low-reader" if rare else "kuzu-reader")
            / "config.json"
        )
    )["classes"]
    test = dataset(root, False, "test", all_codes)
    real = audit["real_idx"].reshape(-1, n)
    assert info["source_key"] == test["key"]
    actual = test["x"][real]
    chart = {"real": actual}
    stored = {}
    comparisons = {}
    if rare:
        methods = ["sample1", "sample4", "sample12"]
        support = np.load(root / "modes" / ("holdout.npz" if holdout else "support.npz"))
        assert np.array_equal(support["codes"], cp)
        train = dataset(root, classes=cp.tolist())
        assert train["key"] == support["key"].item()
        chart["support"] = train["x"][support["idx"]]
        support_rows = train["rows"][support["idx"]]
        if holdout:
            from fewshot import plans

            chart["bicubic"] = rows_of(
                expand(plans(support["charts"], n, "one").reshape(-1, 16, 16)), n
            )
            methods = [
                "single",
                "average",
                "adherence",
                "near",
                "near_dc",
                "token",
                "mixed",
                "projected",
                "central",
                "blank",
            ]
            principal = "projected"
        else:
            for k in [1, 4, 12]:
                t = gather_signals(support["charts"], k)
                chart["bicubic" + str(k)] = rows_of(expand(t), n)
            principal = "sample12"
    else:
        methods = ["g1.00", "g1.65", "g2.40", "class_mean", "no_chart"]
        prev = root / "scribe-test"
        base = np.load(prev / "audit.npz")
        same_case(audit, base)
        initial = np.load(prev / "g1.65.npz")
        chart["base"] = rows_of(initial["ink"], n)
        audit["base_top"] = base["g1.65_top"]
        info["base"] = json.loads(read(prev / "summary.json"))["g1.65"]
        ids = np.load(work / "choices.npz")["ids"]
        bank = Bank(root / "modes")
        chart["bicubic"] = rows_of(expand(bank.avg[ids]), n)
        stored["count"] = bank.freq[ids].reshape(-1, n)
        stored["branch"] = np.asarray(
            [np.flatnonzero(bank.cls == bank.cls[i]).tolist().index(i) + 1 for i in ids]
        ).reshape(-1, n)
        principal = "g1.65"
    for name in methods:
        item = np.load(work / (name + ".npz"))
        if not rare:
            assert np.array_equal(initial["y"], item["y"]) and np.array_equal(
                initial["seed"], item["seed"]
            )
        chart[name] = rows_of(item["ink"], n)
    db, shards, index, _, parts = records(root)
    closest = audit[principal + "_nearest"]
    assert np.isin(closest, parts["train"]).all()
    nearest_rows = index[closest]
    chart["nearest"] = rows_of(gather(root, False, shards, closest.ravel()), n)
    assert np.array_equal(nearest_rows[:, :, 3], np.repeat(cp[:, None], n, axis=1))
    for key in chart:
        if key == principal or key == "nearest":
            continue
        comparisons[key] = confidence(audit[key + "_top"], audit[principal + "_top"], n)
    (work / "compare.json").write_text(json.dumps(comparisons, indent=1) + "\n")
    items = []
    take = 6 if rare else 8
    for i, code in enumerate(cp):
        m = dict(
            cp=int(code),
            kind=char_kind(int(code)),
            seed=info["seed"] + i * n,
            images={},
            top={},
            sources={},
            iou=audit[principal + "_iou"][i, :take].round(4).tolist(),
        )
        source = {"real": test["rows"][real[i]], "nearest": nearest_rows[i]}
        if rare:
            source["support"] = support_rows[i]
        for name, grid in chart.items():
            width = 12 if name == "support" else take
            m["images"][name] = strip(grid[i, :width])
            if name in source:
                m["sources"][name] = [origin(db, row) for row in source[name][:width]]
            if name != "nearest":
                m["top"][name] = audit[name + "_top"].reshape(-1, n)[i].astype("uint8").tolist()
        if not rare:
            m.update({k: v[i, :take].tolist() for k, v in stored.items()})
        items.append(m)
    data = dict(
        items=items,
        holdout=holdout,
        rare=rare,
        principal=principal,
        take=take,
        n=n,
        info=info,
        ci=comparisons,
    )
    write_page(root, "archive", data, filename="few" if holdout else "rare" if rare else "archive")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--rare", action="store_true")
    p.add_argument("--holdout", action="store_true")
    build(**vars(p.parse_args()))

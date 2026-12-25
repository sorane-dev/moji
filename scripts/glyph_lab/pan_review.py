"""Summarize approved binaries and same-source variants. Never choose outlines here.

Optional end-stage evaluation reads only scores and pair IDs, never a font
used as an external reference. All outputs stay outside the font packages.
"""

import argparse
import csv
import shutil
from pathlib import Path

import numpy as np
from pan_package import guard
from pan_plan import digest, read, store
from pan_proof_ivs import cases


def compare(values):
    result = {}
    for a, b in (("flow", "kage"), ("libre", "kage"), ("flow", "libre")):
        delta = values[a] - values[b]
        guard(np.isfinite(delta).all() and len(delta) > 0, "no valid pairs")
        result[a + "_vs_" + b] = dict(
            higher=int((delta > 1e-6).sum()),
            lower=int((delta < -1e-6).sum()),
            same=int((np.abs(delta) <= 1e-6).sum()),
            lower_by_over_5pp=int((delta < -0.05).sum()),
            higher_by_over_5pp=int((delta > 0.05).sum()),
            quantiles_01_50_99=np.quantile(delta, [0.01, 0.5, 0.99]).tolist(),
        )
    return dict(n=len(delta), mean={s: float(v.mean()) for s, v in values.items()}, changes=result)


def terminal(root):
    signatures = {}
    groups = {}
    for folder in ("kage", "libre", "flow"):
        font = root / folder / "pan/Mincho/fonts/BunsenMinchoStudy-MJ.otf"
        token = digest(font)
        p = root / "pan/comparison" / token[:12] / "Mincho/audit/MJ"
        report = read(p / "review.json")
        h = report["sha256"]
        guard(h[font.name] == token and not report["images"], "not a final score report")
        for name in ("pairs.json", "fit.json"):
            guard(digest(p / name) == h[name], "edited report " + name)
        for name in ("index.tsv", "ipamjm.ttf", "pairs.json", "fit_gj"):
            guard(signatures.setdefault(name, h[name]) == h[name], "different test data " + name)
        pairs = read(p / "pairs.json")
        rows = read(p / "fit.json")["rows"]
        group = {
            pair["generated"]: (row["fit"]["iou"], row["fit"].get("preceding_em", False))
            for pair, row in zip(pairs, rows, strict=True)
        }
        guard(len(group) == len(pairs), "repeated generated slot")
        groups[folder] = group
    ids = sorted(k for k in groups["kage"] if not any(g[k][1] for g in groups.values()))
    guard(len(groups["kage"]) == 60783 and len(ids) == 60779, "different cohort")
    common = {s: np.array([g[i][0] for i in ids]) for s, g in groups.items()}
    return dict(
        usage="reference only, excluded from build and selection",
        sha256=signatures,
        metric="IoU, original placement",
        excluding_preceding_em=4,
        **compare(common),
    )


def review(root, external):
    out = root / "review"
    out.mkdir(exist_ok=True)
    folder = root / "pan/evidence"
    old = folder / "named-mj/report.json"
    audit = read(folder / "20261222/report.json")
    guard(
        audit["baseline"] == digest(old) and audit["stats"]["all"]["expected"]["n"] == 59129,
        "snapshot mismatch",
    )
    target = out / "MJ-KAGE.tsv"
    shutil.copyfile(folder / "20261222/comparison.tsv", target)
    registered = cases(root)
    details = out / "same49.tsv"
    fields = ("id", "key", "title", "route", "labels", "official")
    with details.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow([side + "_" + k for side in "ab" for k in fields])
        for pair in registered:
            writer.writerow(
                [" | ".join(pair[s][k]) if k == "labels" else pair[s][k] for s in "ab" for k in fields]
            )
    meta = {}
    for style in ("Mincho", "Gothic"):
        d = root / "collections" / style
        info = read(d / "collection.json")
        archive = d / f"Bunsen{style}Proof-VF.zip"
        package = read(archive.with_suffix(".package.json"))
        guard(
            info["sha256"] == package["collection"] == digest(d / info["collection"])
            and digest(archive) == package["sha256"]
            and info["mapping"] == digest(d / "sources.tsv"),
            "different font",
        )
        evidence = info["evidence"]
        guard(
            sum(v["ink"] for v in evidence.values()) == 125888
            and all(v["positions"] == v["ink"] * 401 for v in evidence.values()),
            "missing weights",
        )
        meta[style] = dict(zip=archive.name, sha256=package["sha256"], evidence=evidence)
    guard(
        meta["Mincho"]["evidence"]["MJ"]["regular"] == read(folder / "aliases/named.json")["font"],
        "different base",
    )
    routes = read(out / "IVD-routes.json")
    guard(
        digest(out / "IVD-routes.tsv") == routes["sha256"]
        and routes["proof"] == meta["Mincho"]["evidence"]["MJ"]["regular"]
        and set(routes["stats"]) == {"20261214", "20261222"}
        and all(s["pairs"] == 11392 for s in routes["stats"].values()),
        "unexpected IVS routes or proof",
    )
    info = dict(
        archives=meta,
        routes=routes,
        comparison=digest(target),
        aliases=digest(details),
        both_registered=sum(p["both"] for p in registered),
        snapshot1=read(old)["stats"],
        snapshot2=audit["stats"],
        checksums=audit["pins"],
    )
    if external:
        info["external"] = terminal(root)
        print(info["external"]["mean"], info["external"]["changes"]["flow_vs_kage"])
    store(out / "summary.json", info)
    print(out, len(registered), info["both_registered"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--external", action="store_true")
    review(**vars(parser.parse_args()))

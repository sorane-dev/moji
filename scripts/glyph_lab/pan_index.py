"""Stage only verified local proof resources. No publishing or remote writes."""

import argparse
import shutil
from collections import Counter
from pathlib import Path

from pan_font import prefix
from pan_plan import GROUPS, SIZES, digest, read, store
from pan_targets import targets
from pan_web import SPAN, directory


def roster(root, web):
    roster = {}
    for g in GROUPS:
        source = read(root / f"pan/plan-{g}.json")
        vertical = {v: int(k) for k, v in source["vertical"].items()}
        roster[g] = [[r["id"].upper(), r["codes"], vertical.get(r["gid"])] for r in source["rows"]]
        if len(roster[g]) != SIZES[GROUPS.index(g)]:
            raise ValueError("corrupt roster")
    name = "roster.json"
    store(web / name, roster)
    return name


def measurements(place, info):
    candidates = ["audit-final", "audit-sweep", "audit", "audit-initial"]
    g = info["group"]
    static = place / "fonts" / (prefix(info["style"], g) + ".otf")
    regular = read(static.with_suffix(".json"))
    if digest(static) != regular["sha"]:
        raise ValueError("changed regular")
    for label in candidates:
        for variant, sha in ((g, regular["sha"]), (g + "-VF", info["sha"])):
            directory = place / label / variant
            if not (directory / "review.json").is_file():
                continue
            summary = read(directory / "review.json")
            if sha not in summary["sha256"].values():
                continue
            for key in ["fit.json", "pairs.json"]:
                if digest(directory / key) != summary["sha256"][key]:
                    raise ValueError("stale audit")
            pairs = read(directory / "pairs.json")
            rows = read(directory / "fit.json")["rows"]
            entries = {}
            for q, r in zip(pairs, rows, strict=True):
                f = r["fit"]
                if q["gid"] != r["gid"]:
                    raise ValueError("mismatched audit")
                entries[q["generated"]] = [
                    None if f.get("preceding_em") else round(q["prior"], 6),
                    round(f["iou"], 7),
                    *[f[f"counters_{s}_{n}"] for n in (24, 128) for s in ("ref", "gen")],
                ]
            return entries, summary["stats"]
    if (info["style"], g) not in (("Mincho", "EX"), ("Gothic", "GJ")):
        raise ValueError("needs a matching font audit")
    return {}, None


def provenance(root, style, group, info):
    rows = read(root / f"pan/plan-{group}.json")["rows"]
    if style == "Gothic":
        direct = set(targets(root, group, info["edits"]))
        transfer = set()
        for name, sha in info["edits"].items():
            file = root / "pan" / style / group / name / "index.json"
            if digest(file) != sha:
                raise ValueError("stale source")
            data = read(file)
            if data["config"].get("transfer"):
                transfer.update(x["gid"] for x in data["report"])
    elif group == "EX":
        direct = (
            {r["gid"] for r in read(root / "pan/serif-targets.json")["EX"]}
            if "serif" in info["edits"]
            else set()
        )
    tiers = []
    for row in rows:
        gid = row["gid"]
        if not gid:
            key = "N"
        elif (group == "GJ" and gid == 1) or (row["source"] == "mj" and not row["audit"]):
            key = "B"
        elif style == "Gothic":
            key = "S" if gid in direct else "T" if gid in transfer else "K"
        elif group == "EX":
            key = "R" if gid in direct else "K"
        elif group == "GJ":
            key = "G"
        else:
            key = "I" if row["source"] == "mj" else "K"
        tiers.append(key)
    return "".join(tiers)


def register(root, web, style, g, final):
    base = root / "pan" / style
    font = base / "fonts" / (prefix(style, g) + "-VF.otf")
    info = read(font.with_suffix(".json"))
    if digest(font) != info["sha"]:
        raise ValueError("changed desktop file")
    face = read(font.with_suffix(".web.json"))
    if face["source"] != info["sha"] or face["span"] != SPAN:
        raise ValueError("wrong tiles")
    folder = web / "fonts" / face["folder"]
    if read(folder / "manifest.json") != face:
        raise ValueError("manifest lost")
    for key, sha in face["tiles"].items():
        if digest(folder / key) != sha:
            raise ValueError("missing or stale subset")
    prior = read(web / "prior" / f"{style}-{g}.json")
    if prior["count"] != info["count"] or digest(web / "prior" / prior["font"]) != prior["sha"]:
        raise ValueError("different baseline")
    checks = read(font.with_suffix(".layout.json"))
    if checks["sha256"] != info["sha"] or checks["unresolved"] or checks["changed"]:
        raise ValueError("unverified cmap or layout")
    metrics, stats = measurements(base, info)
    sources = provenance(root, style, g, info)
    data = dict(measures=metrics, source=sources)
    store(folder / "review.json", data)
    if final:
        report = read(base / g / "passed/report.json")
        if report["config"]["font"] != info["sha"] or report["errors"]:
            raise ValueError("incomplete geometry check")
    return dict(
        folder=face["folder"],
        count=face["count"],
        prior=prior["font"],
        stats=stats,
        checked=final,
        sources=dict(Counter(sources)),
        lookup=digest(folder / "review.json")[:12],
    )


def page(root, web):
    for name in ("html", "css", "js"):
        src = Path(__file__).with_name("pan_view." + name)
        dst = web / ("index.html" if name == "html" else src.name)
        shutil.copyfile(src, dst)


def stage(root, entries, final):
    web = directory(root)
    web.mkdir(exist_ok=True, parents=True)
    files = {}
    for entry in entries:
        style, group = entry.split("-")
        if group not in GROUPS or style not in ("Mincho", "Gothic"):
            raise ValueError("unknown face")
        files.setdefault(style, {})[group] = register(root, web, style, group, final)
    page(root, web)
    plan = roster(root, web)
    store(web / "edition.json", dict(version=1, roster=plan, span=SPAN, faces=files, checked=final))
    for name in ("data", "data-gothic"):
        file = web.parent / name / "meta.json"
        if not file.exists():
            continue
        meta = read(file)
        meta["weight_preview"] = {"version": 1, "styles": list(files)}
        store(file, meta)
    print("local", web, {k: list(v) for k, v in files.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("entries", nargs="+")
    p.add_argument("--final", action="store_true")
    stage(**vars(p.parse_args()))

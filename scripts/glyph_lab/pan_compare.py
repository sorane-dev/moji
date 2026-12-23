"""Stage local MJ master comparisons. Font binaries and reference-only
measurements live in separate trees. Never replace a public font.
"""

import argparse
import os
import shutil
from collections import Counter
from pathlib import Path

from pan_font import prefix
from pan_index import page, register, roster
from pan_open import CANDIDATE, KAGE
from pan_open_extra import effective
from pan_plan import SIZES, digest, read, store
from pan_web import SPAN, directory


def copy_checked(src, dst, sha):
    if digest(src) != sha:
        raise ValueError("tile changed " + str(src))
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copyfile(src, dst)
    if digest(dst) != sha:
        raise ValueError("different browser program")


def add(root, catalog, web, variable, *, learned=False):
    path = root / "pan/Mincho/fonts" / (prefix("Mincho", "MJ") + ("-VF.otf" if variable else ".otf"))
    info = read(path.with_suffix(".json"))
    plan_file = root / "pan/plan-MJ.json"
    plan = read(plan_file)
    if (
        info.get("edition") not in (CANDIDATE, KAGE)
        or info["sha"] != digest(path)
        or info["plan"] != digest(plan_file)
        or info["edition"] != plan["edition"]
        or info["variable"] != variable
        or info["sample"]
        or info["count"] != SIZES[0]
    ):
        raise ValueError("unverified comparison face")
    check = read(path.with_suffix(".layout.json"))
    if check["sha256"] != info["sha"] or check["changed"] or check["unresolved"]:
        raise ValueError("invalid layout")
    if variable:
        verified = read(root / "pan/Mincho/MJ/passed/report.json")
        if (
            verified["config"]["font"] != info["sha"]
            or verified["errors"]
            or verified["positions"] != 65467 * 401
        ):
            raise ValueError("unverified variable comparison")
    variants = read(path.with_suffix(".variants.json"))
    if variants["font"] != info["sha"] or variants["tested"] != 16962 or variants["collapsed"]:
        raise ValueError("unverified variant identities")
    table = effective(root, plan, info["edits"])
    if (
        any(
            r["gid"] != q["gid"] or r["codes"] != [list(x) for x in q["codes"]]
            for r, q in zip(catalog["rows"], table, strict=True)
        )
        or catalog["vertical"] != plan["vertical"]
    ):
        raise ValueError("the text cannot be rendered at equivalent positions")
    chapters = read(path.with_suffix(".web.json"))
    if (
        chapters["source"] != info["sha"]
        or chapters["span"] != SPAN
        or len(chapters["tiles"]) != (SIZES[0] + SPAN - 1) // SPAN
    ):
        raise ValueError("wrong set of tiles")
    place = directory(root) / "fonts" / chapters["folder"]
    dest = web / "fonts" / chapters["folder"]
    dest.mkdir(exist_ok=True, parents=True)
    for k, sha in chapters["tiles"].items():
        copy_checked(place / k, dest / k, sha)
    from pan_direct import witness

    direct = witness(root, info["edits"])
    changed, holdout = set(), {}
    if learned != ("flow" in info["edits"]):
        raise ValueError("different source policy")
    if learned:
        index = root / "pan/Mincho/MJ/flow/index.json"
        if (
            info["edition"] != KAGE
            or list(info["edits"]) != ["direct", "flow"]
            or info["edits"]["flow"] != digest(index)
        ):
            raise ValueError("unverified overlay")
        changed = set(map(int, read(index)["changed"]))
    source = "".join(
        "N"
        if not x["gid"]
        else "D"
        if x["gid"] in direct
        else "F"
        if x["gid"] in changed
        else {"space": "B", "release": "K", "serif": "R"}[x["source"]]
        for x in table
    )
    counts = dict(Counter(source))
    if (
        counts.get("R", 0) != info["source"].get("serif", 0)
        or counts.get("F", 0) != len(changed)
        or sum(counts.get(k, 0) for k in "KDF") != info["source"]["kage"]
    ):
        raise ValueError("unexpected sources in exported file")
    static = path.with_name(prefix("Mincho", "MJ") + ".otf")
    fidelity = read(static.with_suffix(".fidelity.json"))
    if fidelity["font"] != digest(static) or fidelity["changed_advances"]:
        raise ValueError("incomplete or stale fidelity scores")
    ivd = read(static.with_suffix(".ivd.json"))
    if (
        ivd["font"] != fidelity["font"]
        or ivd["registration"]["mapped"]["Moji_Joho"] != 11392
        or len(ivd["pairs"]) != len(variants["same128"])
    ):
        raise ValueError("inconsistent variant list")
    equal = {}
    for row in ivd["pairs"]:
        a, b = row["a"]["gid"], row["b"]["gid"]
        equal.setdefault(a, []).append(b)
        equal.setdefault(b, []).append(a)
    if learned:
        audit = read(static.with_suffix(".holdout.json"))
        cfg = audit["config"]
        if (
            cfg["font"] != fidelity["font"]
            or cfg["edits"] != info["edits"]["flow"]
            or audit["changed"] != len(changed)
            or len(audit["overlap"]) != 1280
            or cfg["parent"] != digest(root.parent / "kage/pan/Mincho/fonts" / static.name)
            or any(r["defects"] or r["n"] != len(changed) for r in audit["reading"].values())
        ):
            raise ValueError("unverified learned comparison")
        holdout = audit["overlap"]
    store(
        dest / "review.json",
        dict(source=source, measures={}, fidelity=fidelity["scores"], equal=equal, holdout=holdout),
    )
    return dict(
        folder=chapters["folder"],
        count=len(source),
        sources=counts,
        sha=info["sha"],
        regular=fidelity["font"],
        same=len(ivd["pairs"]),
        registry=ivd["registration"]["mj_gids"],
        lookup=digest(dest / "review.json")[:12],
        stats=fidelity["stats"]["all"],
    )


def download_links(root, web, entries, variable):
    # Stage only the explicit MJ candidate archives. Never enumerate trial
    # fonts or fall back to an unverified local font of the same family.
    from pan_package import EDITIONS

    links = []
    for edition, stem in EDITIONS.items():
        if stem not in entries:
            continue
        label = "KAGE版" if stem == "Kage" else "Noto併用版"
        for kind in ["VF", "Regular"] if variable else ["Regular"]:
            name = f"BunsenMincho{stem}-MJ-{kind}"
            src = root / "ofl-candidates" / (name + ".zip")
            check = src.with_suffix(".package.json")
            if not check.exists():
                continue
            data = read(check)
            face = entries[stem]["MJ"]
            expected = face["sha" if kind == "VF" else "regular"]
            if (
                data["name"] != src.name
                or data["edition"] != edition
                or data["kind"] != kind
                or data["font"] != expected
                or data["files"].get(name + ".otf") != expected
                or src.stat().st_size != data["bytes"]
            ):
                raise ValueError("package does not correspond to the displayed font")
            dst = web / "packages" / data["sha256"][:12] / src.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            copy_checked(src, dst, data["sha256"])
            form = "可変 300〜700" if kind == "VF" else "標準 400"
            links.append(
                dict(
                    label=f"{label}　{form}（ZIP {data['bytes'] / 1e6:.1f} MB）",
                    path=str(dst.relative_to(web)),
                    sha256=data["sha256"],
                )
            )
    return links


def collection_links(root, web, entries):
    from pan_family import INPUTS
    from pan_plan import GROUPS

    links = []
    for style, title in [("Mincho", "明朝"), ("Gothic", "ゴシック")]:
        base = root / "collections" / style
        stem = f"Bunsen{style}Proof-VF"
        meta = read(base / (stem + ".package.json"))
        src = base / (stem + ".zip")
        if (
            meta["style"] != style
            or meta["name"] != src.name
            or src.stat().st_size != meta["bytes"]
            or meta["files"][stem + ".otc"] != meta["collection"]
            or digest(base / (stem + ".otc")) != meta["collection"]
            or meta["inputs"] != {g: INPUTS[style, g][0] for g in GROUPS}
            or (style == "Mincho" and meta["inputs"]["MJ"] != entries["Kage"]["MJ"]["sha"])
        ):
            raise ValueError("collection does not match the reviewed source files")
        dst = web / "packages" / meta["sha256"][:12] / src.name
        dst.parent.mkdir(exist_ok=True, parents=True)
        copy_checked(src, dst, meta["sha256"])
        links.append(
            dict(
                label=f"文選{title}　可変OTC（ZIP {meta['bytes'] / 1e6:.1f} MB）",
                path=str(dst.relative_to(web)),
                sha256=meta["sha256"],
            )
        )
    return links


def flow_link(root, web, entries):
    if "Flow" not in entries:
        return None
    from pan_learned import FONT, NAME

    src = root / "collections/Flow" / (NAME + ".zip")
    check = src.with_suffix(".package.json")
    if not check.exists():
        return None
    meta = read(check)
    if (
        meta["name"] != src.name
        or meta["font"] != FONT
        or FONT != entries["Flow"]["MJ"]["sha"]
        or meta["files"][NAME + ".otf"] != FONT
        or src.stat().st_size != meta["bytes"]
    ):
        raise ValueError("experimental package mismatch")
    dst = web / "packages" / meta["sha256"][:12] / src.name
    dst.parent.mkdir(exist_ok=True, parents=True)
    copy_checked(src, dst, meta["sha256"])
    return dict(
        label=f"明朝MJ　輪郭補正版（ZIP {meta['bytes'] / 1e6:.1f} MB）",
        path=str(dst.relative_to(web)),
        sha256=meta["sha256"],
    )


def stage(root, mode, with_flow=False, with_collections=False):
    if (with_flow or with_collections) and mode != "variable":
        raise ValueError("learned trial requires the variable comparison")
    web = directory(root)
    catalog = read(root / "pan/plan-MJ.json")
    prior = read(web / "prior/Mincho-MJ.json")
    if prior["count"] != SIZES[0] or digest(web / "prior" / prior["font"]) != prior["sha"]:
        raise ValueError("release mismatch")
    mixed = add(root / "libre", catalog, web, mode == "variable")
    if mode == "release":
        first = dict(name="Base", data=dict(count=SIZES[0], prior=prior["font"]))
    else:
        first = dict(name="Kage", data=add(root / "kage", catalog, web, mode == "variable"))
    label_check = root / "pan/evidence/aliases/named.json"
    if first["name"] == "Kage" and label_check.exists():
        witness = read(label_check)
        cases = read(root / "kage/pan/Mincho/fonts/BunsenMinchoStudy-MJ.ivd.json")
        observed = {tuple(pair["ids"]) for pair in witness["pairs"] if pair["forms"]["identical"]}
        expected = {(pair["a"]["gid"], pair["b"]["gid"]) for pair in cases["pairs"]}
        if (
            witness["font"] != cases["font"]
            or cases["font"] != first["data"]["regular"]
            or observed != expected
            or len(observed) != first["data"]["same"]
        ):
            raise ValueError("mismatched direct render audit")
        first["data"]["confirmed"] = len(observed)
    ref = register(root, web, "Mincho", "MJ", False)
    entries = {first["name"]: {"MJ": first["data"]}}
    if with_flow:
        entries["Flow"] = {"MJ": add(root / "flow", catalog, web, True, learned=True)}
    entries.update(Blend={"MJ": mixed}, Reference={"MJ": ref})
    for record in entries.values():
        record["MJ"]["prior"] = prior["font"]
    page(root, web)
    store(
        web / "comparison.json",
        dict(
            version=1,
            roster=roster(root, web),
            span=SPAN,
            faces=entries,
            checked=mode == "variable",
            mode=mode,
            experiment=flow_link(root, web, entries),
            collections=collection_links(root, web, entries) if with_collections else [],
            downloads=download_links(root, web, entries, mode == "variable"),
        ),
    )
    print(mode, list(entries), mixed["sources"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("mode", choices=["release", "regular", "variable"])
    p.add_argument("--with-flow", action="store_true")
    p.add_argument("--with-collections", action="store_true")
    stage(**vars(p.parse_args()))

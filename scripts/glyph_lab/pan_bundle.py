"""Package certified public binaries. A Duo package never iterates the Pan-CJK set."""

import argparse
from pathlib import Path

from pan_archive import PREFIX, Bundle, encode
from pan_delivery import audit
from pan_notice import duo_readme, ofl_readme, specimen
from pan_package import guard
from pan_plan import FILES, GROUPS, SIZES, read
from pan_publish import identity
from pan_sources import duo_credits, terms

VARIANTS = {"static": "regular", "vf": "variable"}
SUFFIX = {"static": "OTC", "vf": "VF-OTC", "web": "WOFF2"}
DUO = {"MJ": "Duo", "GJ": "Mincho"}
BLANKS = {"MJ": 3, "GJ": 1, "EX": 0}


def axes(report, recipe, style, group):
    cfg, pair = report["config"], recipe["compiled"]
    count, blanks = (61360, 10) if style == "Duo" else (SIZES[GROUPS.index(group)], BLANKS[group])
    guard(
        cfg["style"] == style
        and cfg["group"] == group
        and cfg["source"] == pair["regular"]
        and cfg["font"] == pair["variable"]
        and cfg["step"] == cfg["geometry"] == 1
        and cfg["count"] == report["count"] == count == recipe["count"]
        and report["visible"] == count - 1 - blanks
        and report["positions"] == 401 * report["visible"]
        and not report["errors"],
        f"invalid weight verification {style} {group}",
    )
    return {k: report[k] for k in ("count", "visible", "positions", "flags")}


def certify(bundle, stage, group, *, duo=False):
    style = DUO[group] if duo else bundle.entry["style"].capitalize()
    recipe = read(stage / "masters" / style / group / "recipe.json")
    guard(all(recipe[k] == v for k, v in identity(style, group).items()), "identity mismatch")
    path = stage / "checked" / style / group / "report.json"
    result = axes(read(path), recipe, style, group)
    bundle.add(f"QA/{group}-weights.json", encode(read(path)))
    item = {}
    for key, variant in VARIANTS.items():
        tail = f"-{key}_{group.lower()}.json"
        label = ("duo" if duo else style.lower()) + tail
        record = read(stage / "audit/verified" / label)
        details = read(stage / "audit" / (style.lower() + tail))
        score = audit(details, key == "vf", result["count"])
        layout = record["layout"]
        correct = FILES["mj" if style == "Duo" else style][1]
        guard(
            record["score"] == score
            and record["ots"] == "passed"
            and record["count"] == result["count"]
            and record["version"] == recipe["version"]
            and record["single"] == recipe["compiled"][variant]
            and layout["original"] == correct
            and layout["cases"] == 2 * layout["keys"] == 2 * sum(layout["counts"].values())
            and record["index"] == (0 if duo else GROUPS.index(group)),
            f"unverified component {label}",
        )
        if duo:
            path = stage / "compiled" / style / (recipe["stem"] + ("-VF" if key == "vf" else "") + ".otf")
            guard(record["file"] == path.name and record["sha256"] == record["single"], "wrong standalone")
            bundle.add(group + "/" + path.name, path, record["single"])
        else:
            pair = read(stage / "masters" / style / "collection.json")["compiled"]
            guard(pair[variant] == record["sha256"], "changed collection")
        bundle.add(f"QA/{group}-{key}.json", encode(details))
        item[variant] = record
    guard(item["regular"]["layout"] == item["variable"]["layout"], "inconsistent layout")
    result["verification"] = item
    if group == "MJ":
        checks = stage / "audit"
        if duo:
            quality = read(checks / "duo-fidelity.json")
            repairs = read(checks / "duo-corrections.json")
            guard(
                quality["regular"] == repairs["regular"] == recipe["compiled"]["regular"]
                and quality["source"] == correct
                and quality["count"] == result["visible"]
                and not quality["new_identical_pairs"]
                and repairs["count"] == result["count"]
                and repairs["variable"] == recipe["compiled"]["variable"],
                "wrong Duo QA",
            )
            bundle.add("QA/MJ-corrections.json", encode(repairs))
            bundle.add("QA/MJ-fidelity.json", encode(quality))
        else:
            report = read(checks / (style.lower() + "-mj-variants.json"))
            guard(
                report["font"] == recipe["compiled"]["variable"]
                and report["reference"] == correct
                and not report["collapsed"]
                and report["tested"] == 16962,
                "unreviewed variants",
            )
            bundle.add("QA/MJ-variants.json", encode(report))
    if group == "GJ" and style == "Mincho":
        q = read(stage / "audit/gj-sizes.json")
        guard(
            q["count"] == result["visible"]
            and q["hashes"]["reference"] == FILES["gj"][1]
            and q["hashes"]["proposed"]
            == read(stage / "masters/Mincho/collection.json")["compiled"]["variable"],
            "wrong GJ benchmark",
        )
        bundle.add("QA/GJ-fidelity.json", encode(q))
    return result


def add_web(bundle, folder, style, faces):
    result = read(folder / "browser.json")
    css = folder / ("bunsen-" + style.lower() + "-pancjk.css")
    page = specimen(style)
    guard(page == (folder / "specimen.html").read_text(encoding="utf-8"), "changed specimen")
    bundle.add(css.name, css, result["css"])
    bundle.add("specimen.html", page)
    bundle.add("QA/browser.json", encode(result))
    manifest = css.read_text(encoding="utf-8")
    pairs = {}
    for group, face in faces.items():
        name = identity(style, group)["stem"]
        pieces = []
        for key, variant in VARIANTS.items():
            meta = name + ("-VF" if key == "vf" else "") + ".json"
            ledger = read(folder / meta)
            proof = face["verification"][variant]
            guard(
                ledger["source"] == proof["single"]
                and ledger["slots"] == proof["count"]
                and len(ledger["pieces"]) == (1 if group == "GJ" else 19)
                and sum(p["keys"] for p in ledger["pieces"]) == proof["layout"]["keys"],
                "web coverage mismatch",
            )
            bundle.add("QA/" + meta, encode(ledger))
            files = []
            for entry in ledger["pieces"]:
                file = entry["file"]
                path = folder / file
                guard(
                    path.name == file
                    and file.startswith(name)
                    and file.endswith(".woff2")
                    and entry["size"] == path.stat().st_size
                    and entry["expanded"] < 64 * 1024**2
                    and manifest.count("url('./" + file + "')") == 1,
                    "unsafe webfont",
                )
                bundle.add(file, path, entry["sha256"])
                files.append(file)
            pieces.append(files)
        pairs.update(zip(*pieces, strict=True))
    guard(len(result["tested"]) == len(pairs) == 39 and manifest.count("url(") == 78, "partial CSS")
    for row in result["tested"]:
        ink = row["ink"]
        guard(
            pairs.pop(row["regular"], None) == row["variable"]
            and ink[0] == ink[2]
            and 0 < ink[1][0] < ink[2][0] < ink[3][0],
            "failed browser proof",
        )
    return {"css": css.name, "page": "specimen.html", "browser": result["browser"], "pieces": 78}


def ofl(stage, style, variant):
    stem = f"Bunsen{style}-PanCJK"
    desc = {
        "static": "Regular OTC",
        "vf": "Variable OTC",
        "web": "Regular and variable WOFF2 with CSS and specimen",
    }
    bundle = Bundle(
        stem + "-" + SUFFIX[variant],
        "woff2" if variant == "web" else "otc-" + variant,
        style,
        variant,
        f"{style} MJ, GJ, EX. {desc[variant]}",
    )
    terms(bundle, stage / "masters", style)
    bundle.add("README.txt", ofl_readme(style, variant))
    faces = {g: certify(bundle, stage, g) for g in GROUPS}
    data = {"font_license": "OFL-1.1", "faces": faces}
    if variant == "web":
        data["web"] = add_web(bundle, stage / "web" / style, style, faces)
    else:
        name = stem + ("-VF" if variant == "vf" else "") + ".otc"
        path = stage / "compiled" / style / name
        pair = read(stage / "masters" / style / "collection.json")["compiled"]
        guard(
            all(x["verification"][VARIANTS[variant]]["file"] == name for x in faces.values()), "wrong OTC"
        )
        bundle.add(name, path, pair[VARIANTS[variant]])
    return bundle.write(stage / "out", data)


def duo_bundle(src, stage):
    bundle = Bundle(PREFIX, "duo", "Mincho", "both", "Independent MJ and GJ OTFs, Regular and variable")
    from duo_specimen import specimen as render_duo

    bundle.add("README.txt", duo_readme())
    page = render_duo(stage)
    guard(page == (stage / "web/Duo/specimen.html").read_text(encoding="utf-8"), "changed Duo preview")
    bundle.add("specimen.html", page)
    masters = stage / "masters"
    duo_credits(bundle, src, masters, "MJ/")
    terms(bundle, masters, "Mincho", "GJ/", only_gj=True)
    faces = {g: certify(bundle, stage, g, duo=True) for g in DUO}
    return bundle.write(
        stage / "out", {"font_licenses": {"MJ": "IPA-1.0", "GJ": "OFL-1.1"}, "faces": faces}
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("src", type=Path)
    parser.add_argument("stage", type=Path)
    parser.add_argument("style", choices=["Mincho", "Gothic", "Duo"])
    opts = parser.parse_args()
    if opts.style == "Duo":
        duo_bundle(opts.src, opts.stage)
    else:
        for choice in SUFFIX:
            ofl(opts.stage, opts.style, choice)

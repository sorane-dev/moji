"""Package only the editable source records and their matching licenses."""

import argparse
from pathlib import Path

from pan_archive import PREFIX, Bundle, encode
from pan_notice import editable, mj_notice, ofl_notice, replace_notice
from pan_package import guard
from pan_plan import GROUPS, digest, read
from pan_publish import identity
from rebuild import VARIANTS


def approvals(masters, style):
    root = masters / style
    info = read(root / "approval.json")
    guard(
        info["style"] == style
        and set(info["faces"]) == set(GROUPS)
        and info["mapping"] == digest(root / "sources.tsv"),
        "incomplete ledger",
    )
    for group, entry in info["faces"].items():
        p = root / group / "outlines/index.json"
        guard(
            digest(p) == entry["geometry"] == read(p.parents[1] / "recipe.json")["geometry"],
            "edited release source",
        )
    return info


def terms(bundle, masters, style, folder="", only_gj=False):
    root = masters / style
    info = approvals(masters, style)
    for name, token in info["licenses"].items():
        if only_gj and name not in ("OFL.txt", "LICENSES/NOTO-SERIF-CJK-OFL.txt", "LICENSES/ACGJM-OFL.txt"):
            continue
        bundle.add(folder + name, root / name, token)
    if only_gj:
        lines = (root / "sources.tsv").read_text(encoding="utf-8").splitlines()
        selected = [s for s in lines if s.startswith("GJ\t")]
        guard(len(selected) == 9422, "incomplete GJ data")
        bundle.add(folder + "sources.tsv", "\n".join([lines[0], *selected]) + "\n")
    else:
        bundle.add(folder + "sources.tsv", root / "sources.tsv", info["mapping"])
    bundle.add(folder + "NOTICE.txt", ofl_notice(style, only_gj=only_gj))


def duo_credits(bundle, src, masters, folder, *, whole=True):
    from duo_master import ARCHIVE, LICENSE, TERMS

    path = masters / "Duo/MJ"
    recipe = read(path / "recipe.json")
    bundle.add(folder + TERMS, path / TERMS, LICENSE)
    bundle.add(folder + "NOTICE.txt", mj_notice())
    bundle.add(folder + "REPLACE.txt", replace_notice())
    bundle.add(folder + "sources.tsv", path / "sources.tsv", recipe["mapping"])
    bundle.add(folder + "Moji_Joho.tsv", path / "Moji_Joho.tsv", recipe["ivd"]["mapping"])
    licenses = read(masters / "Mincho/approval.json")["licenses"]
    key = "LICENSES/UNICODE-LICENSE-V3.txt"
    bundle.add(folder + "UNICODE-LICENSE-V3.txt", masters / "Mincho" / key, licenses[key])
    if whole:
        bundle.add(
            folder + "Original/ipamjm00601.zip",
            src / "originals/ipamj-reference-font/ipamjm00601.zip",
            ARCHIVE,
        )


def add_face(bundle, masters, style, group):
    name = f"{style}/{group}/"
    root = masters / style / group
    recipe = read(root / "recipe.json")
    guard(all(recipe[k] == v for k, v in identity(style, group).items()), "wrong face")
    guard(set(recipe["compiled"]) == set(VARIANTS), "missing final hash")
    bundle.add(name + "recipe.json", root / "recipe.json")
    data = root / "outlines/index.json"
    bundle.add(name + "outlines/index.json", data, recipe["geometry"])
    for file, token in read(data)["blocks"].items():
        bundle.add(name + "outlines/" + file, root / "outlines" / file, token)
    for variant, entries in recipe["tables"].items():
        for tag, token in entries.items():
            file = f"{variant}/" + tag.encode("ascii").hex() + ".bin"
            bundle.add(name + file, root / file, token)
    return recipe["compiled"]


def source(masters, pub, out, style):
    spec = Bundle(
        f"Bunsen{style}-PanCJK-Sources",
        "source",
        style,
        "both",
        f"Editable {style} masters, layout tables and reproducible OTF / OTC compiler",
    )
    spec.compiler(collection=True)
    spec.add("README.txt", editable(style))
    prefix = style + "/"
    terms(spec, masters, style, prefix)
    spec.add(prefix + "approval.json", masters / style / "approval.json")
    pair = {}
    for variant, suffix in (("regular", ""), ("variable", "-VF")):
        pair[variant] = digest(pub / style / f"Bunsen{style}-PanCJK{suffix}.otc")
    spec.add(prefix + "collection.json", encode({"style": style, "compiled": pair}))
    compiled = {g: add_face(spec, masters, style, g) for g in GROUPS}
    return spec.write(out, {"font_license": "OFL-1.1", "otf": compiled, "otc": pair})


def duo_source(src, duo, masters, out):
    from duo_master import TOTAL, paths
    from pan_shapes import WIDTH

    spec = Bundle(
        PREFIX + "-Sources",
        "duo-source",
        "Mincho",
        "both",
        "Editable independent MJ and GJ masters, original and MJ development files",
    )
    spec.compiler()
    spec.add("README.txt", editable("Duo"))
    terms(spec, masters, "Mincho", "Mincho/GJ/", only_gj=True)
    duo_credits(spec, src, masters, "Duo/MJ/")
    pairs = {g: add_face(spec, masters, s, g) for s, g in (("Duo", "MJ"), ("Mincho", "GJ"))}
    _, plan, _ = paths(duo)
    prefix = "Duo/MJ/development/"
    recipe = read(masters / "Duo/MJ/recipe.json")
    spec.add(prefix + "pan/plan-MJ.json", plan, recipe["plan"])
    spec.add(prefix + "layout.json", masters / "Duo/MJ/layout.json")
    base = "pan/Mincho/MJ/"
    for start in range(0, TOTAL, WIDTH):
        axis = base + f"axis/{start:05}.json"
        lab = read(duo / axis)
        guard(lab["model"] == recipe["model"], "substituted predictor")
        for relative, key in (
            (axis, None),
            (base + f"axis/{start:05}.npz", lab["sha"]),
            (base + f"regular/{start:05}.json.gz", lab["input"]["regular"]),
            (base + f"prediction/{start:05}.npz", lab["input"]["prediction"]),
        ):
            spec.add(prefix + relative, duo / relative, key)
    if "corrections" in recipe:
        extra = base + "corrections.json"
        spec.add(prefix + extra, duo / extra, recipe["corrections"])
    return spec.write(out, {"font_licenses": {"MJ": "IPA-1.0", "GJ": "OFL-1.1"}, "otf": pairs})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("src", type=Path)
    p.add_argument("stage", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic", "Duo"])
    a = p.parse_args()
    if a.style == "Duo":
        duo_source(a.src, a.stage / "duo", a.stage / "masters", a.stage / "out")
    else:
        source(a.stage / "masters", a.stage / "compiled", a.stage / "out", a.style)

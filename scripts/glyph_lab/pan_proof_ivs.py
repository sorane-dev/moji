"""Local IVS specimen built from the exact production-shaped test programs.

Keep four consecutive, independently encoded Moji_Joho glyphs and every
matching pair in the MJ variant review, without using any third-party PDF.
"""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import freetype as ft
from fontTools.ttLib import TTFont
from pan_direct import GID
from pan_family import INPUTS, source_path
from pan_identical import ink_pair
from pan_package import guard
from pan_plan import digest, reach, read, store
from pan_text import checked_file, retain
from pan_web import directory

PARENT = "e48cf5384fd91d24c53c97a746d07c6df0408c776b4b2b9084f9af4f7b283be5"
LABELS = {
    "Old": "文選明朝 v0.9.0",
    "Kage": "明朝 KAGE版",
    "Blend": "明朝 Noto併用版",
    "Gothic": "文選ゴシック",
}


def describe(case, route):
    seq = case["key"]
    label = "MJ" + route[4:] if route.startswith("jmj-") else ""
    if case["mj"] and label != case["mj"]:
        raise ValueError("MJ key mismatch")
    registrations = [f"{a} {b}" for a, b in case["labels"]]
    return dict(
        id=case["gid"],
        text="".join(map(chr, seq)),
        seq=seq,
        key=" ".join(f"U+{u:04X}" for u in seq),
        title=label or (registrations or [route])[0],
        labels=registrations,
        route=route,
        official=bool(case["mj"]),
    )


def cases(root):
    folder = root / "kage/pan/Mincho/fonts"
    file = folder / "BunsenMinchoStudy-MJ.otf"
    grouping = read(file.with_suffix(".ivd.json"))
    witness = read(root / "pan/evidence/aliases/named.json")
    proof = read(folder / "BunsenMinchoStudy-MJ-VF.variants.json")
    if (
        digest(file) != witness["font"]
        or witness["font"] != grouping["font"]
        or proof["font"] != INPUTS["Mincho", "MJ"][0]
        or proof["collapsed"]
        or len(proof["same128"]) != 49
    ):
        raise ValueError("unverified identical keys")
    named = {tuple(pair["ids"]): pair for pair in witness["pairs"]}
    output = []
    for pair in grouping["pairs"]:
        ids = (pair["a"]["gid"], pair["b"]["gid"])
        row = named[ids]
        if not row["forms"]["identical"] or list(ids) not in proof["same128"]:
            raise ValueError("not a confirmed match")
        a, b = [describe(pair[k], r) for k, r in zip(("a", "b"), row["routes"], strict=True)]
        output.append(dict(a=a, b=b, both=a["official"] and b["official"], same={}))
    if len(output) != 49 or len(named) != 49:
        raise ValueError("incomplete pair manifest")
    return sorted(output, key=lambda p: (not p["both"], p["a"]["id"]))


def register(path, seqs, pairs, label, ots):
    with TTFont(path, fontNumber=0, lazy=True) as face:
        mapped = reach(face)
    if any(mapped[seq] != i for seq, i in seqs.items()):
        raise ValueError("unresolved variation sequence")
    font = ft.Face(str(path), index=0)
    for p in pairs:
        p["same"][label] = ink_pair(font, p["a"]["id"], p["b"]["id"], 128)[2] == 0
    if label in ("Kage", "Old"):
        for w in range(300, 701):
            font.set_var_design_coords([w])
            same = ink_pair(font, GID, GID + 1, 128)[1] == 0
            if same != (label == "Old"):
                raise ValueError(f"unexpected distinction at {w}")
    return retain(path, 0, set(seqs), ots)


def audit_files(root, config):
    old = root / "base/BunsenMincho-PanCJK-VF.otc"
    if digest(old) != PARENT:
        raise ValueError("wrong v0.9.0 comparison")
    files = {"Old": old}
    for k in ["Kage", "Blend", "Gothic"]:
        if config is not None:
            files[k] = checked_file(root, k, "MJ", config)[0]
            continue
        if k == "Blend":
            files[k] = root / "libre/pan/Mincho/fonts/BunsenMinchoStudy-MJ-VF.otf"
            guard(digest(files[k]) == read(files[k].with_suffix(".json"))["sha"], "different Noto trial")
        else:
            style = "Mincho" if k == "Kage" else "Gothic"
            files[k] = source_path(root, style, "MJ")
            guard(digest(files[k]) == INPUTS[style, "MJ"][0], "different study")
    return files


def generate(root, ots, check_only=False):
    web = directory(root)
    config = None if check_only else read(web / "comparison.json")
    files = audit_files(root, config)
    pairs = cases(root)
    seqs = {tuple(q["seq"]): q["id"] for pair in pairs for q in (pair["a"], pair["b"])}
    seqs.update({(0x2B9E4, 0xE0100 + i): GID - 2 + i for i in range(4)})
    inventory = {}
    fonts = {}
    for label, path in files.items():
        screen = register(path, seqs, pairs, label, ots)
        fonts[label] = screen.pop("data")
        inventory[label] = dict(source=digest(path), **screen)
        print(label, screen["keys"], screen["glyphs"], sum(q["same"][label] for q in pairs), flush=True)
    guard(
        all(q["same"]["Kage"] for q in pairs) and sum(q["both"] for q in pairs) == 8,
        "unexpected same pairs",
    )
    if check_only:
        return
    doc = Path(__file__).with_name("pan_proof_ivs.html").read_text()
    terms = []
    for entry in config["collections"]:
        path = web / entry["path"]
        guard(digest(path) == entry["sha256"], "other collection")
        with ZipFile(path) as z:
            for filename in z.namelist():
                if filename in ("NOTICE.txt", "OFL.txt") or filename.startswith("LICENSES/"):
                    value = z.read(filename).decode()
                    if value not in terms:
                        terms.append(value)
    terms.append(
        "Bunsen Mincho MJ v0.9.0 (c) 2026 moji contributors. Bunsen Mincho Blend MJ includes selected Noto Serif CJK JP glyphs. All embedded specimens are subsets under SIL OFL 1.1. See the associated notices above."
    )
    report = read(root / "pan/evidence/20261222/report.json")
    guard(report["stats"]["ivd"]["expected"]["n"] == 11390, "not the reviewed edition")
    data = dict(fonts=fonts, names=LABELS, pairs=pairs, terms=terms, stats=report["stats"])
    guard(doc.count("/*DATA*/") == 1, "expected one block")
    html = doc.replace(
        "/*DATA*/", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    )
    place = web / "variants"
    place.mkdir(parents=True, exist_ok=True)
    for path in (place / "index.html", root / "collections/BunsenVariants.html"):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(html)
        tmp.replace(path)
    dest = place / "index.html"
    store(
        place / "check.json",
        dict(
            page=digest(dest), sources=inventory, report=digest(root / "pan/evidence/20261222/report.json")
        ),
    )
    config["variants"] = dict(path="variants/", sha=digest(dest))
    store(web / "comparison.json", config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--ots", type=Path, default=Path("ots-sanitize"))
    parser.add_argument("--check-only", action="store_true")
    generate(**vars(parser.parse_args()))

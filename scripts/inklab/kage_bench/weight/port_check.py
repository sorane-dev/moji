"""Prove that the distributable CLI patch still renders the measured paths."""

from argparse import ArgumentParser
from pathlib import Path
import json
import subprocess
from fontTools.ttLib import TTFont
from sources import hash_of
from ..probe import DEFAULT, PIN, DUMP, IPAMJ, ACGJM, CATALOG, OVERLAY, MINCHO, GOTHIC
from ..readback import pair
from ..report import write
from .build import HOME
from .port import PORT, BINARY, PATCH


def check_one(path, control, weight, volume, gothic, mode):
    title = {300: "Light", 400: "Regular", 500: "Medium"}[weight]
    if weight == 400:
        assert hash_of(path) == hash_of(control)
    with TTFont(path, checkChecksums=2) as f, TTFont(control, checkChecksums=2) as g:
        assert set(f.reader.keys()) == set(g.reader.keys())
        for k in f.reader.keys():
            if k in ("name", "CFF "):
                continue
            a, b = f.reader[k], g.reader[k]
            if k == "head":
                assert (a[:8], a[12:]) == (b[:8], b[12:])
            else:
                assert a == b, (path, k)
        assert f["OS/2"].usWeightClass == weight and f.getGlyphOrder() == g.getGlyphOrder()
        names = f["name"]

        def name(k, lang=0x0409):
            row = names.getName(k, 3, 1, lang)
            return row.toUnicode() if row else None

        for lang, fam in [
            (0x409, "Bunsen Gothic" if gothic else "Bunsen Mincho"),
            (0x411, "文選ゴシック" if gothic else "文選明朝"),
        ]:
            family = fam + " " + volume
            full = family + " " + title
            assert name(4, lang) == full and name(2, lang) == "Regular"
            assert name(1, lang) == (family if weight == 400 else full)
            assert (name(16, lang) or name(1, lang)) == family
            assert (name(17, lang) or name(2, lang)) == title
        if mode == "cff":
            a, b = f["CFF "].cff, g["CFF "].cff
            assert a.fontNames == [name(6)]
            assert [s.bytecode for s in a.GlobalSubrs] == [s.bytecode for s in b.GlobalSubrs]
            sa = a.topDictIndex[0].CharStrings
            sb = b.topDictIndex[0].CharStrings
            for label in f.getGlyphOrder():
                assert sa[label].bytecode == sb[label].bytecode, label
        return dict(
            sha=hash_of(path),
            size=path.stat().st_size,
            control=hash_of(control),
            glyphs=len(f.getGlyphOrder()),
            ps=name(6),
            weight=weight,
            names={k: name(k) for k in (1, 2, 4, 16, 17)},
        )


def check(o, label):
    gothic = label == "gothic"
    root = PORT / "proof"
    root.mkdir(exist_ok=True, parents=True)
    cff = label != "default"
    regular = label in ("default", "regular", "gothic")
    prefix = "BunsenGothic" if gothic else "BunsenMincho"
    tag = "" if regular else "-" + label.title()
    expected = "regular" if label == "default" else label
    manifest = root / ("manifest" + tag + ".json")
    args = [
        BINARY,
        "build-font",
        "--dump",
        o.dump,
        "--ipamj",
        IPAMJ,
        "--acgjm",
        ACGJM,
        "--ai-catalog",
        o.repo / CATALOG,
        "--overlay-kage",
        o.repo / OVERLAY,
        "--params",
        o.repo / (GOTHIC if gothic else MINCHO),
        "--style",
        "gothic" if gothic else "mincho",
        "--set",
        "all",
        "--verify",
        "true",
        "--out",
        root,
    ]
    if not regular:
        args.extend(["--weight", label])
    elif label == "regular":
        args.extend(["--weight", "regular"])
    if cff:
        args.append("--otf")
    if not o.reuse:
        log = PORT / (label + ".log")
        with log.open("w") as f:
            subprocess.run(args, check=True, stdout=f, stderr=subprocess.STDOUT)
        (PORT / (label + ".manifest.json")).write_bytes(manifest.read_bytes())
    audit = json.loads((PORT / (label + ".manifest.json")).read_bytes())
    assert audit["optical"] == dict(
        weight="Regular" if regular else label.title(), response="Balanced", otf=cff
    )
    files = {}
    for volume in ("MJ", "GJ"):
        for mode in ("ttf", "cff") if cff else ("ttf",):
            stock = pair(expected, volume, mode)
            control = stock if regular else HOME / "fonts/balanced" / label / stock.name
            name = prefix + tag + "-" + volume + stock.suffix
            files[name] = check_one(
                root / name,
                control,
                {"light": 300, "medium": 500}.get(label, 400),
                volume,
                gothic,
                mode,
            )
    print(label, len(files), audit["total_seconds"], flush=True)
    return dict(elapsed=audit["total_seconds"], files=files)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("jobs", nargs="*", default=["default", "regular", "light", "medium", "gothic"])
    o = p.parse_args()
    results = {}
    for label in o.jobs:
        assert label in ("default", "regular", "light", "medium", "gothic")
        results[label] = check(o, label)
        write(PORT / "results.json", dict(pin=PIN, patch=hash_of(PORT / PATCH), results=results))

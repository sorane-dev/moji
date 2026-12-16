"""Which endpoint changes are still useful after changing the renderer?

Build matched GJ volumes in a scratch catalog. Require untouched CharStrings
and glyf records for all unrelated glyphs, not just the 2,706 under review.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
import freetype as ft
import cv2
import numpy as np
from ..probe import DEFAULT, DUMP, CATALOG, MINCHO, GOTHIC, ACGJM, IPAMJ, OVERLAY
from ..draft import amend
from ..review import collect
from ..signals import lines, single, ROOT, PROFILES, locate
from ..readback import pair, SCRIPTS, BINS
from ..hires import placed, read_ref, FORMATS, GRIDS, unmatched
from .build import HOME
from .cli import BIN
from .challenge import Target

WIDE = (*GRIDS, (384, 0.25), (768, 0.0), (1024, 0.75))


def original(method, label, mode):
    raw = pair(label, "GJ", mode)
    return HOME / "fonts" / method / label / raw.name if label in ("light", "medium") else raw


def check(a, b, codes, keys, mode):
    with TTFont(a) as orig, TTFont(b) as final:
        assert orig.getGlyphOrder() == final.getGlyphOrder()
        for k in ["cmap", "name"]:
            assert orig.reader[k] == final.reader[k]
        selected = {orig.getBestCmap()[codes[k]] for k in keys}
        assert len(selected) == len(keys)
        if mode == "ttf":
            diff = {g for g in orig.getGlyphOrder() if orig["glyf"][g] != final["glyf"][g]}
        else:

            def glyphs(font):
                return font["CFF "].cff.topDictIndex[0].CharStrings

            pre, post = glyphs(orig), glyphs(final)
            diff = {g for g in orig.getGlyphOrder() if pre[g].bytecode != post[g].bytecode}
        assert diff <= selected, sorted(diff - selected)[:15]
        print(
            b,
            len(diff),
            "changed,",
            len(orig.getGlyphOrder()) - len(selected),
            "controls",
            flush=True,
        )
        return len(diff)


def build(o, root, plan, chars):
    catalog = single(o.repo / CATALOG)
    rows = {r["figure_name"]: r for r in catalog["items"]}
    keys = [r["gj"] for r in plan["items"]]
    for r in plan["items"]:
        row = rows[r["gj"]]
        row["kage"] = amend(row["kage"], r["edit"])
    root.mkdir(exist_ok=True, parents=True)
    private = root / "shadow.json"
    private.write_text(json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + "\n")
    result = {}
    for label in PROFILES:
        gothic = label == "gothic"
        ttf = root / (label + ".ttf")
        args = [
            BIN,
            "build-font",
            "--dump",
            o.dump,
            "--ipamj",
            IPAMJ,
            "--acgjm",
            ACGJM,
            "--ai-catalog",
            private,
            "--overlay-kage",
            o.repo / OVERLAY,
            "--params",
            o.repo / (GOTHIC if gothic else MINCHO),
            "--style",
            "gothic" if gothic else "mincho",
            "--set",
            "gj",
            "--verify",
            "true",
            "--out",
            ttf,
            "--otf",
        ]
        if label in ("light", "medium"):
            args.extend(
                [
                    "--weight",
                    label,
                    "--response",
                    o.method,
                    "--family",
                    "Ink Lab Weight Test GJ",
                    "--family-ja",
                    "作字比較用明朝 GJ",
                ]
            )
        else:
            args.extend(
                [
                    "--family",
                    "Bunsen Gothic GJ" if gothic else "Bunsen Mincho GJ",
                    "--family-ja",
                    "文選ゴシック GJ" if gothic else "文選明朝 GJ",
                ]
            )
        if not o.reuse:
            with (root / (label + ".log")).open("w") as f:
                subprocess.run(args, check=True, stdout=f, stderr=subprocess.STDOUT)
        result[label] = {}
        for mode in FORMATS:
            before = original(o.method, label, mode)
            after = ttf.with_suffix(before.suffix)
            result[label][mode] = check(before, after, chars, keys, mode)
            if not o.reuse:
                subprocess.run(
                    [
                        BINS / "printed",
                        ROOT / "audit.jsonl",
                        ACGJM,
                        after,
                        root / (label + "-" + mode),
                    ],
                    check=True,
                )
    return result


def high(o, keys, root, codes):
    rows = {k: [] for k in keys}
    with TemporaryDirectory() as tmp:
        face = read_ref(tmp)
        for grid in WIDE:
            target = placed(face, *grid)
            sets = {}
            for label in ("light", "medium"):
                for mode in FORMATS:
                    before = original(o.method, label, mode)
                    after = root / (label + before.suffix)
                    sets[label, mode] = (placed(before, *grid), placed(after, *grid))
            for key in keys:
                c = chr(codes[key])
                ref = Target(target.draw(c))
                part = {"side": grid[0], "phase": grid[1], "test": {"light": {}, "medium": {}}}
                for (label, mode), (a, b) in sets.items():
                    x, y = ref.find(a.draw(c)), ref.find(b.draw(c))
                    f, r = unmatched(x, y)
                    part["test"][label][mode] = dict(before=x, after=y, fixed=f, added=r)
                rows[key].append(part)
            print(grid, len(keys), flush=True)
    return rows


def run(o):
    cv2.setNumThreads(1)
    rows = lines(ROOT / "audit.jsonl")
    codes = {q["gj"]: q["cp"] for q in rows}
    plan = collect(o.repo, True)
    keys = [r["gj"] for r in plan["items"]]
    root = HOME / "shadows" / o.method
    changed = build(o, root, plan, codes)
    summary = {k: {} for k in keys}
    refmask = np.memmap(ROOT / "pairs.u8", dtype="uint8", mode="r").reshape(-1, 128, 128)
    offset = 0
    refs = {}
    for r in rows:
        if r["gj"] in keys:
            refs[r["gj"]] = refmask[offset]
        offset += 17 if r["was"] else 9
    for label in PROFILES:
        for mode in FORMATS:
            first = (
                HOME / "fonts" / o.method / label / mode
                if label in ("light", "medium")
                else ROOT / (mode + "-" + SCRIPTS[label])
            )
            second = root / (label + "-" + mode)
            masks = [
                np.memmap(p.with_suffix(".u8"), dtype="uint8", mode="r").reshape(-1, 128, 128)
                for p in (first, second)
            ]
            pre, post = [lines(p.with_suffix(".jsonl")) for p in (first, second)]
            for i, (r, a, b) in enumerate(zip(rows, pre, post, strict=True)):
                assert r["name"] == a["name"] == b["name"]
                key = r["gj"]
                if key not in keys:
                    assert a == b, key
                    continue
                x = locate(refs[key], masks[0][i], a)
                y = locate(refs[key], masks[1][i], b)
                gone, bad = unmatched(x, y)
                summary[key].setdefault(label, {})[mode] = dict(
                    before=x, after=y, fixed=gone, added=bad
                )
    info = dict(
        freetype=ft.version(), changed=changed, quick=summary, high=high(o, keys, root, codes)
    )
    (root / "evidence.json").write_text(json.dumps(info, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=DEFAULT)
    p.add_argument("--dump", type=Path, default=DUMP)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("method")
    run(p.parse_args())

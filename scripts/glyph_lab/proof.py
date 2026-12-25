"""Generate and independently verify an offline GJ proof, with local PUA only."""

import argparse
import base64
import csv
import gzip
import html
import json
import shutil
import tempfile
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import read
from editions import DISPLAY, FOLDERS
from editions import WEB as WEB_EDITION
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.woff2 import compress, haveBrotli
from highres import ACGJM
from metrics import save_json
from outline import compile_otf, set_origin
from prepare import digest, render
from quality import SIZES, metrics

FINE = ("fine1", "fine2", "fine5", "fusion1", "kanji1", "rescan1", "micro1", "peer1")
LATTICE = ("lattice13", "signed13", "signed10", *DISPLAY)
PRECISE = ("precise10", "precise13", *LATTICE)
COLLECTED = {"ten": "ten", "thirteen": "all", **{name: name for name in PRECISE}}
MULTIPLE = (*FINE, "cross", "pinned", "scale4", "grid4", *COLLECTED)
EXPERIMENTS = ("scale1", "grid1", "repair", "phase", "voting", *MULTIPLE)


def canvas_sizes(label):
    if label in WEB_EDITION:
        from browser_audit import SIZES as BROWSER
        return BROWSER
    return ()


def acquired_sizes(label, plan):
    if label in FINE:
        controls = plan["profiles"][label]
        return controls, [s for s in SIZES if s not in controls] or plan["untrained"]
    if label in COLLECTED:
        from cross_size import EXTRA
        from scale_data import INTERMEDIATE
        from scale_sensors import SMALL

        sizes = (
            *SIZES,
            *EXTRA,
            *(
                SMALL
                if label in ("thirteen", "precise13", "lattice13", "signed13", *DISPLAY)
                else ()
            ),
        )
        return sorted(sizes), list(INTERMEDIATE)
    return (
        plan["inputs"] if label in MULTIPLE else [256],
        plan["heldout"] if label in MULTIPLE or label in ("scale1", "grid1") else [],
    )


def check_acquired(font, metadata, rows, sizes, audit):
    from fidelity import Master

    teacher = Master(ACGJM, metadata)
    model = ft.Face(str(font))
    gids = [model.get_char_index(0xF0000 + i) for i in range(len(rows))]
    for size in sizes:
        key = str(size)
        (group,) = (part for part in audit.values() if key in part["sizes"])
        set_origin(teacher.face, size)
        set_origin(model, size)
        changes, clipped, overflow = [], [], []
        losses = 0
        for r, a, b in zip(rows, teacher.gids, gids, strict=True):
            m = metrics(
                render(teacher.face, a, size, clipped), render(model, b, size, overflow)
            )
            r[key] = m
            if m["changed"]:
                r["pass"] = False
                changes.append(r["id"])
            losses += m["lost"]
        if (
            clipped
            or overflow
            or changes != group["changed"][key]
            or losses != group["sizes"][key]["lost"]
        ):
            raise ValueError(f"additional render audit mismatch at {size}")


def verify(font, n, expected, outline="CFF ", expected_overflow=None):
    with TTFont(font, checkChecksums=2) as tt:
        cmap = tt.getBestCmap()
        if (
            not cmap
            or set(cmap) != set(range(0xF0000, 0xF0000 + n))
            or len(set(cmap.values())) != n
        ):
            raise ValueError("preview mapping must be one-to-one")
        if outline not in tt or tt["maxp"].numGlyphs != n + 1:
            raise ValueError("bad outline or glyph count")
        glyphs = tt.getGlyphSet()
        for name in cmap.values():
            pen = BoundsPen(glyphs)
            glyphs[name].draw(pen)
            if pen.bounds is None or not np.isfinite(pen.bounds).all():
                raise ValueError(f"empty or invalid outline {name}")
    face = ft.Face(str(font))
    for s in SIZES:
        set_origin(face, s)
        overflow = []
        for i in range(n):
            gid = face.get_char_index(0xF0000 + i)
            outside = []
            if not gid or not np.array_equal(
                render(face, gid, s, outside), expected[s][i]
            ):
                raise ValueError(f"proof differs from audit at glyph {i}, size {s}")
            if outside:
                overflow.append(i + 1)
        if overflow != (expected_overflow[s] if expected_overflow is not None else []):
            raise ValueError(f"proof overflow differs from audit at size {s}")


def experiment_path(root, label):
    if label in FOLDERS:
        return root / FOLDERS[label] / "selection.json"
    if label in ("rescan1", "micro1"):
        return root / label[:-1] / "selection.json"
    if label == "peer1":
        return root / "peer-image/selection.json"
    if label == "anchor13":
        return root / "anchors/selection.json"
    if label == "series13":
        return root / "continuum/selection.json"
    if label == "native13":
        return root / "native/selection.json"
    if label == "kanji1":
        return root / "single/mj/selection.json"
    if label == "fusion1":
        return root / "fusion/selection.json"
    if label in FINE:
        return root / "large-input/selection.json"
    if label == "press13":
        return root / "press/selection.json"
    if label in DISPLAY:
        return root / "display/selection.json"
    if label in LATTICE:
        return root / "lattice/selection.json"
    return (
        root
        / (
            "precision"
            if label in PRECISE
            else "collect"
            if label in COLLECTED
            else label
        )
        / "selection.json"
    )


def create(root, out, label="repair"):
    selection = experiment_path(root, label)
    folder = selection.parent / "gj"
    plan = read(selection)
    method = label if label in FINE else COLLECTED.get(label, plan["winner"])
    record = read(folder / f"{method}.json")
    grid = record.get("grid", 2048)
    multiple = label in MULTIPLE
    inputs, heldout = acquired_sizes(label, plan)
    verified = inputs if multiple else list(SIZES)
    independent = {}
    extra = bool(heldout)
    if label in FINE:
        for row in record["rows"]:
            row["pass"] = not any(
                row[str(s)]["changed"] or row[str(s)]["overflow"]
                for s in inputs
                if s in SIZES
            )
        if label == "fine5":
            stats = record["heldout"]["untrained"]
        else:
            changed = {
                str(s): [r["id"] for r in record["rows"] if r[str(s)]["changed"]]
                for s in heldout
            }
            stats = {
                "changed": changed,
                "passed": len(record["rows"]) - len(set().union(*changed.values())),
            }
        for s, ids in stats["changed"].items():
            for name in ids:
                independent.setdefault(name, []).append(int(s))
    elif extra:
        stats = (
            read(folder / f"{method}-transfer.json")
            if label in PRECISE
            else read(folder / "independent.json")[method]
        )
        if set(map(int, stats["changed"])) != set(heldout):
            raise ValueError("unexpected auxiliary audit")
        for s, ids in stats["changed"].items():
            for name in ids:
                independent.setdefault(name, []).append(int(s))
    source = root / "gj/manifest.json"
    if record["ordering"] != digest(source):
        raise ValueError("changed GJ order")
    metadata = read(source)["rows"]
    n = len(metadata)
    expected = {
        s: np.memmap(folder / f"{method}-{s}.raw", np.uint8, "r", shape=(n, s, s))
        for s in SIZES
    }
    data = method if label in (*COLLECTED, *FINE) else "selected"
    with gzip.open(folder / f"{data}.json.gz", "rt") as f:
        batch = json.load(f)
    if (
        len(batch["paths"]) != n
        or batch["side"] != 2048
        or grid not in (2048, 4096, 16384)
    ):
        raise ValueError("unrecognized outline set")
    if extra and (
        n - len(independent) != stats["passed"]
        or not set(independent) <= {r["id"] for r in metadata}
    ):
        raise ValueError("inconsistent extra size results")
    out.mkdir(parents=True, exist_ok=False)
    font = out / "gj-local-preview.otf"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        path = Path(tmp) / "proof.otf"
        if grid == 16384:
            from dense_fit import emit

            masks, nbytes, over = emit(batch, SIZES, grid, False, path)
        else:
            masks, nbytes, over = compile_otf(
                batch,
                SIZES,
                font_args=["--upem", str(grid), "--no-simplify"],
                font_output=path,
            )
        if (
            nbytes != record["bytes"]
            or any(over.values())
            or any(not np.array_equal(masks[s], expected[s]) for s in SIZES)
        ):
            raise ValueError("cached vector paths and renders disagree")
        del masks
        verify(path, n, expected)
        if label in (*COLLECTED, *FINE):
            if record["selection"] != digest(selection):
                raise ValueError("changed acquisition policy")
            check_acquired(
                path,
                metadata,
                record["rows"],
                sorted(set(inputs) - set(SIZES)),
                {"extra": record["heldout"]["extra"]}
                if label in FINE
                else read(folder / f"{method}-aux.json"),
            )
        path.replace(font)
    with (out / "mapping.csv").open("w", encoding="utf-8", newline="") as handle:
        tab = csv.writer(handle)
        tab.writerow(
            [
                "id",
                "local_pua",
                "cursive_candidate",
                "structure_match_all",
                "changed_sizes",
                "missing_sizes",
                "risk",
                "local_edit",
                "extra_changes",
            ]
        )
        for i, (r, m) in enumerate(zip(record["rows"], metadata, strict=True)):
            if r["id"] != m["id"]:
                raise ValueError("row id mismatch")

            def flagged(k, row=r):
                return " ".join(str(s) for s in verified if row[str(s)][k])

            tab.writerow(
                [
                    r["id"].upper(),
                    f"U+{0xF0000 + i:05X}",
                    int(m["cursive"]),
                    int(r["pass"]),
                    flagged("changed"),
                    flagged("lost"),
                    "" if multiple else record["risk"][i],
                    int(bool(record["correction"][i])),
                    " ".join(map(str, sorted(independent.get(r["id"], [])))),
                ]
            )
    license_file = ACGJM.with_name("LICENSE")
    if license_file.exists():
        shutil.copyfile(license_file, out / "SOURCE-LICENSE.txt")
    save_json(
        out / "manifest.json",
        {
            "mode": "thirteen-plus-three-canvas"
            if label in WEB_EDITION
            else {
                1: "one-image",
                2: "two-images",
                5: "five-images",
                4: "four-images",
                10: "ten-images",
                13: "thirteen-images",
            }[len(inputs)],
            "inputs": inputs,
            "canvas_inputs": list(canvas_sizes(label)),
            "extra_sizes": heldout,
            "units_per_em": grid,
            "experiment": label,
            "winding_diagnostic": label.startswith("signed"),
            "method": method,
            "glyphs": n,
            "verified_sizes": verified,
            "source_font": ACGJM.name,
            "source_font_hash": digest(ACGJM),
            "source_notice": digest(license_file) if license_file.exists() else None,
            "font": digest(font),
            "mapping": digest(out / "mapping.csv"),
            "sources": digest(source),
            "selection": digest(selection),
            "audit": digest(folder / f"{method}.json"),
            "scope": "Local PUA for raster inspection only. No official mapping or public release.",
        },
    )
    print(font, n, nbytes, "verified", len(verified) * n, "renders")


def proof_rows(out, threshold, verified=SIZES):
    with (out / "mapping.csv").open(encoding="utf-8", newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            cp = 0xF0000 + i
            changed = list(map(int, r["changed_sizes"].split()))
            lost = list(map(int, r["missing_sizes"].split()))
            if (
                r["local_pua"] != f"U+{cp:05X}"
                or bool(int(r["structure_match_all"])) == bool(changed)
                or not set(lost) <= set(changed) <= set(verified)
            ):
                raise ValueError("inconsistent proof metadata")
            yield {
                "id": r["id"],
                "pua": r["local_pua"],
                "cp": cp,
                "changed": changed,
                "lost": lost,
                "low": threshold is not None and float(r["risk"]) <= threshold,
                "cursive": bool(int(r["cursive_candidate"])),
                "edit": bool(int(r["local_edit"])),
                "extra": list(map(int, r.get("extra_changes", "").split())),
            }


def viewer(root, out):
    from reference_fonts import embed

    meta = read(out / "manifest.json")
    label = meta.get("experiment", "repair")
    if label not in EXPERIMENTS:
        raise ValueError("unrecognized proof experiment")
    selection = experiment_path(root, label)
    font = out / "gj-local-preview.otf"
    notice = out / "SOURCE-LICENSE.txt"
    if (
        digest(font) != meta["font"]
        or digest(out / "mapping.csv") != meta["mapping"]
        or not meta["source_notice"]
        or digest(notice) != meta["source_notice"]
        or digest(selection) != meta["selection"]
    ):
        raise ValueError("sources or attribution changed")
    gate = root / "qa/selection.json" if label == "repair" else selection
    if label == "repair" and digest(gate) != read(selection)["config"]["selection"]:
        raise ValueError("changed QA thresholds")
    multiple = label in MULTIPLE
    rows = list(
        proof_rows(
            out,
            None if multiple else read(gate)["thresholds"]["0.97"],
            meta["verified_sizes"],
        )
    )
    if len(rows) != meta["glyphs"] or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("incorrect glyph count or duplicate GJ ids")
    fmt = "opentype"
    if haveBrotli:
        packed = font.with_suffix(".woff2")
        if not packed.exists():
            compress(font, packed)
        with TTFont(font) as original, TTFont(packed) as web:
            # WOFF2 changes the checksum adjustment and sets head.flags bit 11.
            if (
                set(original.keys()) != set(web.keys())
                or any(
                    original.getTableData(k) != web.getTableData(k)
                    for k in original.keys()[1:]
                    if k != "head"
                )
                or original["head"].unitsPerEm != web["head"].unitsPerEm
            ):
                raise ValueError("packed font differs from verified OTF")
        font, fmt = packed, "woff2"
    data = base64.b64encode(font.read_bytes()).decode("ascii")
    uri = "data:font/" + font.suffix[1:] + ";base64," + data
    info = json.dumps(
        rows, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    template = Path(__file__).with_suffix(".html")
    references, credit = embed(root, meta)
    body = (
        template.read_text()
        .replace("/*MODEL*/", template.with_name("proof_model.mjs").read_text())
        .replace("/*FONT*/", uri)
        .replace(
            "<!--WINDING-->",
            '<p class="bad">輪郭の向きを検証する診断版です。描画環境によって画の一部が消える場合があるため、配布用には使えません。</p>'
            if label.startswith("signed")
            else "",
        )
        .replace("/*FORMAT*/", fmt)
        .replace("/*REFERENCES*/", references)
        .replace("/*HAS_REFERENCE*/false", json.dumps(bool(references)))
        .replace("/*MULTI*/false", json.dumps(multiple))
        .replace("/*INPUTS*/[]", json.dumps(meta.get("inputs", [256])))
        .replace("/*CANVAS*/[]", json.dumps(meta.get("canvas_inputs", [])))
        .replace("/*EXTRA*/[]", json.dumps(meta.get("extra_sizes", [])))
        .replace("/*ROWS*/[]", info)
        .replace("/*NOTICE*/", html.escape(notice.read_text()) + credit)
    )
    file = out / "index.html"
    tmp = file.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(file)
    print(file, fmt, len(rows), "glyphs", file.stat().st_size, "bytes")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--viewer-only", action="store_true")
    p.add_argument("--label", choices=EXPERIMENTS, default="repair")
    a = p.parse_args()
    if not a.viewer_only:
        create(a.root, a.out, a.label)
    viewer(a.root, a.out)

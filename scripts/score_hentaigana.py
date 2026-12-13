# /// script
# requires-python = ">=3.12"
# dependencies = ["freetype-py==2.5.1", "numpy==2.5.5", "pillow==13.0.0", "scipy==1.18.1"]
# ///
"""Compare standard KAGE candidates to IPAmj and an unused reference, Noto."""

import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
from statistics import mean

import freetype as ft
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion, distance_transform_edt

NOTO_SHA256 = "94d31f3669977a8464d7f4c6597a2c0bacab636e70548e1a3184ffc7e0a5abf1"
CODES = range(0x1B001, 0x1B11F)
PNG = "data:image/png;base64,"
SIZE = 256
METRICS = ("raw", "aligned", "boundary", "score")


def load_rows(path):
    text = path.read_text()
    if path.suffix == ".html":
        text = text.split("const rows=", 1)[1]
        rows, _ = json.JSONDecoder().raw_decode(text)
    else:
        rows = json.loads(text)
    if (
        len(rows) != len(CODES)
        or {r["cp"] for r in rows} != {f"U+{c:X}" for c in CODES}
        or len({r["id"] for r in rows}) != len(CODES)
    ):
        raise ValueError("expected 286 distinct hentaigana rows")
    return sorted(rows, key=lambda r: (-r["score"], r["cp"]))


def noto_face(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != NOTO_SHA256:
        raise ValueError("expected Noto Serif Hentaigana v1.000 from Google Fonts")
    font = ft.Face(str(path))
    gids = {font.get_char_index(c) for c in CODES}
    if 0 in gids or len(gids) != len(CODES):
        raise ValueError("incomplete or duplicated cmap")
    font.set_pixel_sizes(0, SIZE)
    return font


def render(font, cp, weight):
    font.set_var_design_coords([weight])
    font.load_char(cp, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    g = font.glyph
    m = g.bitmap
    x, y = g.bitmap_left, round(0.88 * SIZE) - g.bitmap_top
    if (
        g.advance.x != SIZE * 64
        or m.pitch != m.width
        or min(x, y) < 0
        or max(x + m.width, y + m.rows) > SIZE
    ):
        raise ValueError(f"unexpected em box for U+{cp:X} at {weight}")
    result = np.zeros((SIZE, SIZE), dtype=np.uint8)
    result[y : y + m.rows, x : x + m.width] = np.array(m.buffer, dtype=np.uint8).reshape(
        m.rows, m.width
    )
    return result


def alpha(url):
    if not url.startswith(PNG):
        raise ValueError("expected PNG data URL")
    with Image.open(io.BytesIO(base64.b64decode(url[len(PNG) :], validate=True))) as im:
        if im.size != (SIZE, SIZE) or "A" not in im.getbands():
            raise ValueError("expected 256px alpha channel")
        return np.asarray(im.getchannel("A"))


def data_url(mask):
    image = Image.new("RGB", (SIZE, SIZE), "#132732")
    image.putalpha(Image.fromarray(mask))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return PNG + base64.b64encode(out.getvalue()).decode()


def iou(a, b):
    return int((a & b).sum()) / int((a | b).sum())


class Shape:
    def __init__(self, mask):
        if mask.shape != (SIZE, SIZE):
            raise ValueError("expected 256px square mask")
        self.raw = mask >= 128
        y, x = self.raw.nonzero()
        if not x.size:
            raise ValueError("empty glyph")
        crop = mask[y.min() : y.max() + 1, x.min() : x.max() + 1]
        h, w = (max(1, round(n * 224 / max(crop.shape))) for n in crop.shape)
        y0, x0 = (SIZE - h) // 2, (SIZE - w) // 2
        self.aligned = np.zeros_like(self.raw)
        scaled = Image.fromarray(crop).resize((w, h), Image.Resampling.BILINEAR)
        self.aligned[y0 : y0 + h, x0 : x0 + w] = np.asarray(scaled) >= 128
        self.edge = self.aligned ^ binary_erosion(self.aligned)
        self.proximity = np.exp(-distance_transform_edt(~self.edge) / 4)


def compare(a, b):
    raw = iou(a.raw, b.raw)
    aligned = iou(a.aligned, b.aligned)
    boundary = float((a.proximity[b.edge].mean() + b.proximity[a.edge].mean()) / 2)
    score = (raw + 2 * aligned + 2 * boundary) / 5
    return dict(zip(METRICS, (raw, aligned, boundary, score)))


def evaluate(row, font, previews):
    cp = int(row["cp"].removeprefix("U+"), 16)
    ipa, current, proposal = row["drawings"]
    candidates = {"current": current, "proposal": proposal}
    if "fit" in row:
        candidates["seed"] = row["fit"]["seed_url"]
        candidates["control"] = row["fit"]["control_url"]
    if previews:
        preview = json.loads((previews / f"{cp:X}.json").read_text())
        if not np.array_equal(alpha(preview["reference"]), alpha(ipa)):
            raise ValueError("mismatched preview for " + row["id"])
        if "fit" in row:
            if preview["base_kage"] != row["proposed"]:
                raise ValueError("wrong width profile for " + row["id"])
            candidates["width"] = preview["width_only"]
        candidates["variable"] = preview["variable"]
    noto = render(font, cp, 400)
    refs = {"ipa": Shape(alpha(ipa)), "noto": Shape(noto)}
    refs.update({f"w{w}": Shape(render(font, cp, w)) for w in (300, 500)})
    result = {k: row[k] for k in ("cp", "id", "target", "version", "flags")}
    result["downstream"] = len(row["downstream"])
    result["dependent"] = len(row["dependent"])
    result["pinned"] = len(row["pinned"])
    result["agreement"] = compare(refs["ipa"], refs["noto"])["score"]
    for name, url in candidates.items():
        shape = Shape(alpha(url))
        if name == "proposal" and (shape.raw[[0, -1], :].any() or shape.raw[:, [0, -1]].any()):
            result["flags"] = list(dict.fromkeys([*result["flags"], "描画枠に接触"]))
        for key, ref in refs.items():
            metrics = compare(shape, ref)
            for metric, value in metrics.items():
                if key in ("ipa", "noto") or metric == "score":
                    result[f"{name}_{key}_{metric}"] = value
        result[name] = (result[name + "_ipa_score"] + result[name + "_noto_score"]) / 2
    for name, old in (("proposal", "score"), ("current", "original")):
        if abs(result[name + "_ipa_raw"] - row[old]) > 1e-7:
            raise ValueError("IPAmj IoU mismatch for " + row["id"])
    for key in ("ipa", "noto", "w300", "w500"):
        result["delta_" + key] = (
            result["proposal_" + key + "_score"] - result["current_" + key + "_score"]
        )
    result["delta"] = result["proposal"] - result["current"]
    if "fit" in row:
        for name in ("seed", "control", "proposal"):
            f = row["fit"]["shared" if name == "proposal" else name]
            if abs(result[name] - f["score"]) > 1e-7:
                raise ValueError("search score mismatch for " + row["id"])
        result["fit_gain"] = result["proposal"] - result["seed"]
        result["fit_noto"] = result["proposal_noto_score"] - result["seed_noto_score"]
        result["fit_ipa"] = result["proposal_ipa_score"] - result["seed_ipa_score"]
        result["kage"] = row["proposed"]
    result["images"] = {"ipa": ipa, "noto": data_url(noto), **candidates}
    return result


def rank(rows):
    """Input is sorted by the original IPAmj IoU. Keep both ranks for comparison."""
    for i, r in enumerate(rows, 1):
        r["old_rank"] = i
    rows.sort(key=lambda r: (-r["proposal"], r["cp"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
        r["both"] = min(r["delta_ipa"], r["delta_noto"]) > 0
        r["stable"] = (
            r["both"]
            and min(r["delta_w300"], r["delta_w500"]) > 0
            and r["proposal_noto_raw"] >= r["current_noto_raw"]
            and r["proposal_noto_aligned"] >= r["current_noto_aligned"]
        )
        r["unanimous"] = all(
            r[f"proposal_{key}_{metric}"] > r[f"current_{key}_{metric}"]
            for key in ("ipa", "noto")
            for metric in METRICS[:3]
        )
        r["shortlist"] = (
            i <= 100
            and r["stable"]
            and not r["flags"]
            and not r["dependent"]
            and not r["pinned"]
            and r["downstream"] <= 3
        )


def report(rows, out, source):
    out.mkdir(exist_ok=True, parents=True)
    keys = [
        "rank",
        "old_rank",
        "id",
        "cp",
        "target",
        "version",
        "current",
        "proposal",
        "delta",
        "delta_ipa",
        "delta_noto",
        "agreement",
        "both",
        "stable",
        "shortlist",
    ]
    keys += [k for k in rows[0] if k not in keys and k != "images"]
    for name, subset in [
        ("all286", rows),
        ("top100", rows[:100]),
        ("shortlist", [r for r in rows if r["shortlist"]]),
    ]:
        with (out / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(keys)
            for r in subset:
                values = dict(r, flags="・".join(r["flags"]))
                writer.writerow(
                    [
                        round(values[k], 7) if isinstance(values[k], float) else values[k]
                        for k in keys
                    ]
                )
    summary = {
        "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "noto_sha256": NOTO_SHA256,
        "freetype": ft.version(),
    }
    by_ipa = sorted(rows, key=lambda r: (-r["proposal_ipa_score"], r["cp"]))
    for name, subset in [
        ("all", rows),
        ("ipa100", by_ipa[:100]),
        ("old100", [r for r in rows if r["old_rank"] <= 100]),
        ("top100", rows[:100]),
    ]:
        summary[name] = {
            k: mean(r[k] for r in subset) for k in keys if isinstance(rows[0][k], float)
        }
        summary[name].update(
            {k: sum(r[k] for r in subset) for k in ("both", "stable", "shortlist", "unanimous")}
        )
        summary[name]["in_top100"] = sum(r["rank"] <= 100 for r in subset)
        summary[name]["in_old100"] = sum(r["old_rank"] <= 100 for r in subset)
        summary[name]["noto_raw_improved"] = sum(
            r["proposal_noto_raw"] > r["current_noto_raw"] for r in subset
        )
    summary["sensitivity"] = {}
    for ipa_weight in (0.4, 0.6):

        def weighted(r, ipa_weight=ipa_weight):
            return (
                ipa_weight * r["proposal_ipa_score"] + (1 - ipa_weight) * r["proposal_noto_score"]
            )

        alternate = sorted(rows, key=weighted, reverse=True)[:100]
        summary["sensitivity"][str(ipa_weight)] = sum(r["rank"] <= 100 for r in alternate)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    template = Path(__file__).with_suffix(".html").read_text()
    data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (out / "review.html").write_text(template.replace("__DATA__", data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="planning review.html or check.json")
    parser.add_argument("noto", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--previews", type=Path)
    args = parser.parse_args()
    face = noto_face(args.noto)
    results = [evaluate(r, face, args.previews) for r in load_rows(args.source)]
    rank(results)
    report(results, args.out, args.source)

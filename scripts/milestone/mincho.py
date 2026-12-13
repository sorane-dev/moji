"""Fit a Mincho-only candidate on IPAmj. Score the frozen choice on Noto."""

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from align import normalize
from PIL import Image
from score import iou, topology


def jis_rows(root):
    with (root / "site/comparison.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["level"] in ("1", "2", "3", "4")]
    if len(rows) != 10050 or len({r["jis"] for r in rows}) != 10050:
        raise ValueError("expected one glyph per JIS kanji")
    return rows


def prepare(root, out):
    out.mkdir(parents=True, exist_ok=True)
    rows = jis_rows(root)
    inputs = []
    last = -1
    for r in rows:
        n, i = divmod(int(r["index"]), 256)
        if n != last:
            chunk = json.loads((root / "chunks" / f"{n:03}.json").read_text())
            last = n
        src = chunk[i]
        if src["kage"] != r["kage"] or src["cp"] != r["cp"] or src["src"] != "0":
            raise ValueError(r["kage"])
        inputs.append({k: src[k] for k in ("kage", "gid", "cp", "raw", "deps")})
    (out / "inputs.json").write_text(json.dumps(inputs))
    print("inputs", len(inputs), flush=True)
    last = -1
    with (out / "previous.bin").open("wb") as f:
        for r in rows:
            n, i = divmod(int(r["index"]), 8)
            if n != last:
                tile = cv2.imread(
                    str(root / "site/tiles" / f"{n}.png"), cv2.IMREAD_GRAYSCALE
                )
                last = n
            masks = (
                255
                - tile[256 * i : 256 * (i + 1)]
                .reshape(256, 6, 256)
                .transpose(1, 0, 2)[[0, 1, 4, 5]]
            )
            masks.tofile(f)
    print("previous", len(rows), flush=True)


NAMES = ("standard", "brush", "control", "guided", "selected")
COLUMNS = ("ipa", "noto", *NAMES)
PARTIAL = ("g75", "g50", "g25")


def choose(data):
    """Use IPAmj only. Guard islands and counters separately before comparing ink."""
    best = "standard"
    for candidates in (("control", "guided"), PARTIAL):
        for key in candidates:
            if any(
                data[key + c] > data["standard" + c] for c in ("_islands", "_holes")
            ):
                continue
            if data[key + "_ipa"] > data[best + "_ipa"]:
                best = key
        if best != "standard":
            break
    return best


def measure(masks, rows, start):
    metrics = {}
    ref = np.asarray([topology(m) for m in masks["ipa"]])
    for name in (*NAMES[:-1], *PARTIAL):
        images = masks[name]
        counts = np.asarray([topology(m) for m in images])
        metrics[name + "_islands"], metrics[name + "_holes"] = np.abs(counts - ref).T
        metrics[name + "_gap"] = metrics[name + "_islands"] + metrics[name + "_holes"]
        metrics[name + "_ipa"] = iou(images >= 128, masks["ipa"] >= 128)
    result = []
    for j, s in enumerate(rows):
        d = {k: s[k] for k in ("jis", "level", "cp", "ref", "kage", "strokes")}
        d.update(idx=start + j, char=chr(int(s["cp"].removeprefix("U+"), 16)))
        d.update({k: v[j].item() for k, v in metrics.items()})
        for key, old in [("standard", "standard"), ("brush", "fitted")]:
            assert abs(d[key + "_ipa"] - float(s[old + "_primary"])) < 1e-10
            assert d[key + "_gap"] == sum(
                abs(int(s["primary_" + prop]) - int(s[old + "_" + prop]))
                for prop in ("cc", "holes")
            )
        d["pick"] = choose(d)
        result.append(d)
    masks["selected"] = np.stack([masks[d["pick"]][j] for j, d in enumerate(result)])
    for key in PARTIAL:
        del masks[key]
    # Only after selection, open the Noto comparison. 48px remains diagnostic.
    normalized = {
        k: np.stack([normalize(v) for v in images])
        for k, images in masks.items()
        if k != "ipa"
    }
    small = {
        k: np.stack(
            [cv2.resize(v, (48, 48), interpolation=cv2.INTER_AREA) for v in images]
        )
        for k, images in masks.items()
        if k != "noto"
    }
    for name in NAMES:
        metrics[name + "_noto"] = iou(masks[name] >= 128, masks["noto"] >= 128)
        metrics[name + "_normalized"] = iou(normalized[name], normalized["noto"])
        metrics[name + "_ipa48"] = iou(small[name] >= 128, small["ipa"] >= 128)
    for j, d in enumerate(result):
        d.update({k: v[j].item() for k, v in metrics.items()})
        assert abs(d["standard_noto"] - float(rows[j]["standard_noto"])) < 1e-10
        assert abs(d["brush_noto"] - float(rows[j]["fitted_noto"])) < 1e-10
        for field in ("_ipa", "_islands", "_holes", "_gap"):
            d["selected" + field] = d[d["pick"] + field]
    return result


def score(root, out):
    rows = jis_rows(root)
    prev = np.memmap(
        out / "previous.bin", dtype=np.uint8, mode="r", shape=(len(rows), 4, 256, 256)
    )
    site = out / "site"
    (site / "tiles").mkdir(parents=True, exist_ok=True)
    results = []
    for start in range(0, len(rows), 128):
        group = rows[start : start + 128]
        stem = out / "five" / f"{start // 128:03}"
        meta = json.loads(stem.with_suffix(".json").read_text())
        assert [(r["cp"], r["kage"]) for r in group] == [
            (m["cp"], m["kage"]) for m in meta
        ]
        pair = np.fromfile(stem.with_suffix(".bin"), np.uint8).reshape(
            len(group), 5, 256, 256
        )
        masks = dict(
            zip(
                (*COLUMNS[:6], *PARTIAL),
                [*prev[start : start + 128].swapaxes(0, 1), *pair.swapaxes(0, 1)],
            )
        )
        chunk = measure(masks, group, start)
        results.extend(chunk)
        for i in range(0, len(group), 8):
            tile = np.full((2048, 256 * len(COLUMNS)), 255, np.uint8)
            for col, key in enumerate(COLUMNS):
                strip = masks[key][i : i + 8].reshape(-1, 256)
                tile[: len(strip), col * 256 : (col + 1) * 256] = 255 - strip
            Image.fromarray(tile).save(
                site / "tiles" / f"{(start + i) // 8}.png", compress_level=1
            )
        print(start, len(results), flush=True)
    with (site / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    return results


def summary(rows):
    info = {}
    for name in NAMES:
        stats = {}
        for metric in ("ipa", "noto", "normalized", "ipa48", "gap"):
            a = np.array([r[name + "_" + metric] for r in rows])
            base = np.array([r["standard_" + metric] for r in rows])
            stats[metric] = {
                "mean": float(a.mean()),
                "up": int((a > base).sum()),
                "down": int((a < base).sum()),
                "zero": int((a == 0).sum()),
            }
        info[name] = stats
    info["usage"] = {
        key: sum(r["pick"] == key for r in rows)
        for key in ("guided", "control", "standard", *PARTIAL)
    }
    return info


def run(root, out):
    cv2.setNumThreads(1)
    data = score(root, out)
    result = {
        str(l): summary([r for r in data if not l or int(r["level"]) == l])
        for l in range(5)
    }
    (out / "site/summary.json").write_text(json.dumps(result, indent=2))
    print(result["0"]["usage"])
    viewer(out)


def viewer(out):
    site = out / "site"
    with (site / "results.csv").open() as f:
        data = list(csv.DictReader(f))
    for r in data:
        for k in r:
            if k == "idx" or k.endswith("_gap"):
                r[k] = int(r[k])
            elif k.endswith(("_ipa", "_ipa48", "_normalized", "_noto")):
                r[k] = float(r[k])
    (site / "data.js").write_text(
        "const rows=" + json.dumps(data, separators=(",", ":")) + ";"
    )
    (site / "index.html").write_text(
        Path(__file__).with_name("mincho.html").read_text()
    )


if __name__ == "__main__":
    {"prepare": prepare, "score": run}[sys.argv[1]](*map(Path, sys.argv[2:]))

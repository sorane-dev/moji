"""Measure aligned-by-em masks. Each output tile contains eight rows, six columns."""

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ENGINES = ("original", "legacy", "standard", "fitted")
COLUMNS = ("primary", "noto", *ENGINES)


def jis_cells():
    """JIS X 0213:2004 via the codec. Other plane-2 rows decode as JIS X 0212."""
    cells = {}
    for plane in (1, 2):
        for ku in range(1, 95):
            if plane == 2 and ku < 78 and ku not in (1, 3, 4, 5, 8, 12, 13, 14, 15):
                continue
            for ten in range(1, 95):
                encoded = (b"" if plane == 1 else b"\x8f") + bytes(
                    (ku + 160, ten + 160)
                )
                try:
                    chars = encoded.decode("euc_jis_2004")
                except UnicodeDecodeError:
                    continue
                cp = "_".join(f"U+{ord(c):04X}" for c in chars)
                if cp in cells:
                    raise ValueError(cp)
                cells[cp] = f"{plane}-{ku:02}-{ten:02}"
    assert len(cells) == 11233
    return cells


def level(cell):
    if not cell:
        return None
    plane, ku, ten = map(int, cell.split("-"))
    if plane == 2:
        return 4
    if ku < 14:
        return 0
    if (16, 1) <= (ku, ten) <= (47, 51):
        return 1
    if (48, 1) <= (ku, ten) <= (84, 6):
        return 2
    return 3


def topology(mask):
    # Remove subpixel flecks at 128px. Ink is 8-connected, background 4-connected.
    small = cv2.resize(mask, (128, 128), interpolation=cv2.INTER_AREA)
    ink = (small >= 128).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(ink, connectivity=8)[2][1:]
    holes = cv2.connectedComponentsWithStats(1 - ink, connectivity=4)[2][1:]
    x, y, w, h, area = holes.T
    return int((stats[:, 4] >= 4).sum()), int(
        ((area >= 4) & (x > 0) & (y > 0) & (x + w < 128) & (y + h < 128)).sum()
    )


def iou(a, b):
    # Both arrays are boolean and have one mask per row.
    common = np.count_nonzero(a & b, axis=(1, 2))
    union = np.count_nonzero(a | b, axis=(1, 2))
    return common / np.maximum(union, 1)


def chunk(root, source, cells, tiles):
    key = source.stem
    rows = json.loads(source.read_text())
    info = json.loads((root / "renders" / source.name).read_text())
    assert len(rows) == len(info)
    masks = {}
    errors = {}
    for name in COLUMNS:
        if name in ("legacy", "original"):
            file = root / name / (key + ".bin")
            if file.with_suffix(".json").exists():
                errors[name] = json.loads(file.with_suffix(".json").read_text())
        else:
            file = root / "renders" / f"{key}-{name}.bin"
        masks[name] = np.fromfile(file, dtype=np.uint8).reshape(len(rows), 256, 256)
    if tiles:
        for j in range(0, len(rows), 8):
            tile = np.full((8 * 256, len(COLUMNS) * 256), 255, np.uint8)
            for col, images in enumerate(masks.values()):
                strip = images[j : j + 8].reshape(-1, 256)
                tile[: len(strip), col * 256 : (col + 1) * 256] = 255 - strip
            Image.fromarray(tile).save(
                root / "site" / "tiles" / f"{int(key) * 32 + j // 8}.png",
                compress_level=1,
            )
    binary = {k: v >= 128 for k, v in masks.items()}
    ink = {k: v.any((1, 2)) for k, v in binary.items()}
    pairs = [(k, t) for k in ENGINES for t in ("primary", "noto")] + [
        ("primary", "noto"),
        ("standard", "original"),
        ("legacy", "original"),
        ("fitted", "standard"),
    ]
    scores = {(a, b): iou(binary[a], binary[b]) for a, b in pairs}
    for i, (r, m) in enumerate(zip(rows, info)):
        assert r["kage"] == m["id"] and int(r["gid"]) == m["gid"]
        assert ink["noto"][i] == ("noto_gid" in m)
        cp = r["cp"]
        gj = r["src"] == "1"
        cell = None if gj else cells.get(cp)
        active = bool(ink["primary"][i])
        record = {
            "index": int(key) * 256 + i,
            "source": "GJ" if gj else "IPA",
            "gid": m["gid"],
            "ref": r["ref_diff"],
            "kage": m["id"],
            "cp": cp,
            "jis": cell,
            "level": level(cell),
            "strokes": m["strokes"],
            "noto_gid": m.get("noto_gid"),
            "active": active,
            "brush": "brush" in m,
            "cut": m.get("cut"),
            "hook": m.get("hook"),
            "terminals": m.get("terminals"),
        }
        for k in ENGINES:
            record[k + "_error"] = errors.get(k, {}).get(m["id"]) or (
                "empty" if active and not ink[k][i] else None
            )
        for (a, b), values in scores.items():
            record[a + "_" + b] = (
                float(values[i]) if active and ink[a][i] and ink[b][i] else None
            )
        for k, v in masks.items():
            cc, holes = topology(v[i]) if active and ink[k][i] else (None, None)
            record[k + "_cc"] = cc
            record[k + "_holes"] = holes
        yield record


def main(root, start=0, end=275):
    cv2.setNumThreads(1)
    cells = jis_cells()
    (root / "site" / "tiles").mkdir(exist_ok=True, parents=True)
    dest = root / "scores"
    dest.mkdir(exist_ok=True)
    for n in range(start, end):
        key = f"{n:03}"
        rows = list(chunk(root, root / "chunks" / (key + ".json"), cells, True))
        with (dest / (key + ".csv")).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        print(key, len(rows), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), *map(int, sys.argv[2:]))

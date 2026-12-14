"""Build alternatives for proofreading. Only formula strings reach the generator.

Keep each printable hypothesis, both part IDs, and the preparation parameters.
Printed coverage and the coordinates of the two parts are available even when
the disputed character has no code point and there is no reference image.
"""

import argparse
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import zlib

import numpy as np
import torch

from cubic import build_otf, map_box, turn_box
from elastic_axes import contact, coupled, imprint
from fragment_print import Workshop
from part_clearance import clear
from pieces_data import STYLES
from polish import refine
from print_data import Face
from sources import ROOT, hash_of

VERSION = 1
PRESENT = ("raw", "axes", "pressure", "narrow", "restraint")
COMMANDS = ["moveTo", "lineTo", "curveTo", "closePath"]


def pack(shape):
    # Record exactly the grid an OTF will contain. Retain both part IDs.
    return [
        [
            "".join(str(COMMANDS.index(x)) for x in ops),
            np.rint(pts.astype(np.float64) * (1000.0 / 128.0)).astype(int).tolist(),
        ]
        for ops, pts in shape
    ]


def unpack(saved):
    return [
        (tuple(COMMANDS[int(x)] for x in ops), np.asarray(pts, dtype=np.float64) * 0.128)
        for ops, pts in saved
    ]


def normalized(paths):
    return [unpack(pack(s)) for s in paths]


def alternatives(book, q, j, box, image, surface):
    dst = turn_box(box, q[0] == "⿱")
    offers = []
    for rank, (shape, src, tag) in enumerate(book.options(q, j, box, n=5)):
        base = map_box(shape, dst, src)
        ink = imprint(base).astype(np.float32) / 255.0
        overlap = float((ink * image).sum() / max(1.0, float(ink.sum())))
        score = overlap - 0.003 * rank + 0.04 * tag["quality"]
        value = tag | dict(
            rank=rank,
            original_box=src.tolist(),
            to_box=dst.tolist(),
            agreement=overlap,
            score=score,
        )
        offers.append((score, value, base))
    offers.sort(key=lambda x: -x[0])
    out = []
    # Keep the closest match and up to two alternatives. Repeated shapes
    # from different witnesses count only once.
    seen = set()
    for _, value, shape in offers:
        raster = imprint(shape, 64)
        key = np.packbits(raster >= 128).tobytes()
        if key in seen:
            continue
        seen.add(key)
        axes = coupled(shape, surface)[0]
        pressure = refine(axes, surface, 2.8)
        restrained = [
            (a, 0.62 * x + 0.38 * y) for (a, x), (b, y) in zip(axes, pressure, strict=True)
        ]
        out.append(dict(info=value, raw=shape, axes=axes, pressure=pressure, restraint=restrained))
        if len(out) >= 3:
            break
    return out


def pool(book, q, pos, pred, counts, sd):
    surface = contact(pred)
    mask = pred.astype("float32") / 255.0
    sides = [alternatives(book, q, j, b, mask, surface) for j, b in enumerate(pos)]
    entries = []
    for x, y in product(range(len(sides[0])), range(len(sides[1]))):
        used = [sides[0][x], sides[1][y]]
        for mode in PRESENT if x == y == 0 else ["narrow", "restraint"]:
            part = [r["pressure" if mode == "narrow" else mode] for r in used]
            move = 0.0
            if mode in ["narrow", "restraint"]:
                part, move = clear(part, q[0] == "⿱", 0.65, 0.66)
            entries.append(
                dict(
                    mode=mode,
                    picks=[x, y],
                    shift=float(move),
                    paths=normalized(part),
                    sources=[r["info"] for r in used],
                )
            )
    return dict(ids=q, sd=sd.tolist(), count=counts.tolist(), candidates=entries, field=pred)


def plans(book, formulas):
    _, pos, sd = book.arrange.plan(formulas, book.style)
    pred, _, counts = book.model.generate(formulas, book.style)
    return [
        pool(book, q, b, img, n, t)
        for q, b, img, n, t in zip(formulas, pos, pred, counts, sd, strict=True)
    ]


def print_plans(rows):
    # Use actual CFF encoding, not a simulated raster. Temporary character
    # codes are never emitted by a proof font or used to look up a reference.
    shapes = [v for row in rows for v in row["candidates"]]
    font = build_otf(
        {0xF0000 + i: sum(v["paths"], []) for i, v in enumerate(shapes)}, "Ink Lab Test"
    )
    with TemporaryDirectory(prefix="inkproof-") as directory:
        path = Path(directory) / "test.otf"
        path.write_bytes(font)
        face = Face(path)
        for i, v in enumerate(shapes):
            v["ink"] = face.draw(chr(0xF0000 + i))
            if v["ink"] is None:
                raise ValueError("校正案が空です")


def encode(rows):
    cells = []
    fields = []
    info = []
    for row in rows:
        item = {k: v for k, v in row.items() if k not in ("field", "candidates")}
        fields.append(row["field"])
        item["candidates"] = []
        for v in row["candidates"]:
            c = {k: v0 for k, v0 in v.items() if k not in ("paths", "ink")}
            c["outlines"] = [pack(p) for p in v["paths"]]
            cells.append(v["ink"])
            item["candidates"].append(c)
        info.append(item)
    data = json.dumps(info, ensure_ascii=False, separators=(",", ":")).encode()
    return dict(
        cells=np.stack(cells),
        field=np.stack(fields),
        rec=np.frombuffer(zlib.compress(data, 3), dtype=np.uint8),
    )


def decode(path):
    with np.load(path) as data:
        info = json.loads(zlib.decompress(data["rec"].tobytes()))
        cells, field = data["cells"], data["field"]
    count = 0
    for row, im in zip(info, field, strict=True):
        row["field"] = im
        for c in row["candidates"]:
            c["paths"] = [unpack(p) for p in c.pop("outlines")]
            c["ink"] = cells[count]
            count += 1
    if count != len(cells):
        raise ValueError("校正案の個数が違います")
    return info


def folder(root, split, style):
    return root / ("check-" + split) / style


def materialize(root, split, book, reuse=False, limit=0):
    t = monotonic()
    raw = book.pieces.rows[split]
    selected = [(c, q) for c, q, j in raw if min(book.model.bank.support(q))][: limit or None]
    held = {c for name, group in book.pieces.rows.items() if name != "train" for c, _, _ in group}
    out = folder(root, split, book.style)
    if limit:
        out = out.parent / ("pilot-" + out.name)
    out.mkdir(exist_ok=True, parents=True)
    cfg = dict(
        letters=selected,
        version=VERSION,
        model=book.model.fingerprint,
        place=book.arrange.version,
        parts=book.bank.version,
        source=hash_of(book.source_file),
        files=[],
    )
    previous = out / "design.json"
    if reuse and previous.exists():
        if json.loads(previous.read_text()) != json.loads(json.dumps(cfg)):
            raise ValueError("作字計画が前回と違います")
    previous.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    total = 0
    for i in range(0, len(selected), 12):
        jobs = selected[i : i + 12]
        f = out / f"pool-{i:04}.npz"
        if f.exists() and reuse:
            records = decode(f)
        else:
            records = plans(book, [q for c, q in jobs])
            print_plans(records)
            for (c, q), row in zip(jobs, records, strict=True):
                for case in row["candidates"]:
                    assert all(
                        d["letter"] not in held
                        and d["formula"][0] == q[0]
                        and d["formula"][s + 1] == q[s + 1]
                        for s, d in enumerate(case["sources"])
                    )
            tmp = f.with_suffix(".tmp.npz")
            np.savez_compressed(tmp, **encode(records))
            tmp.replace(f)
        assert [v["ids"] for v in records] == [q for c, q in jobs]
        cfg["files"].append([f.name, hash_of(f)])
        total += sum(len(v["candidates"]) for v in records)
        if i % 48 == 0:
            print(split, book.style, i, len(selected), total, round(monotonic() - t, 2), flush=True)
        if len(book.slot) > 500:
            book.slot.clear()
    cfg["candidates"] = total
    (out / "index.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")
    print("written", split, book.style, total, "in", round(monotonic() - t, 2), flush=True)


def stored(path):
    index = json.loads((path / "index.json").read_text())
    offset = 0
    for file, digest in index["files"]:
        if hash_of(path / file) != digest:
            raise ValueError("校正案のデータが変更されています")
        rows = decode(path / file)
        select = index["letters"][offset : offset + len(rows)]
        if [q for c, q in select] != [r["ids"] for r in rows]:
            raise ValueError("校正案の順序が違います")
        yield select, rows
        offset += len(rows)
    assert offset == len(index["letters"])


def main(a):
    torch.set_num_threads(a.threads)
    for style in a.styles:
        book = Workshop(a.root, style)
        try:
            for split in a.split:
                materialize(a.root, split, book, a.reuse, a.limit)
        finally:
            book.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--reuse", action="store_true")
    p.add_argument("--styles", nargs="+", choices=STYLES, default=STYLES)
    p.add_argument(
        "--split", nargs="+", default=["val", "test", "gallery"], choices=["val", "test", "gallery"]
    )
    main(p.parse_args())

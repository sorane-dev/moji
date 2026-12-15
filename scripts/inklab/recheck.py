"""Standalone proof of every item in the new evaluation.

The browser shows the exact binary masks used for the component audit.
Measurements and markers come after freezing both generated fonts.
"""

from argparse import ArgumentParser
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import zlib

import numpy as np
from proof_errors import ISSUES, sites
from print_data import ORDER
from pieces_data import STYLES
from score_loops import draws, predictions
from sources import HERE, ROOT, hash_of
from tree_data import Corpus
from viewer import stylesheet

NAME = "optical"


def read(file):
    return json.loads(file.read_text())


def prepare(root):
    db = Corpus(root, check=True)
    summary = read(root / "native-comparison-test.json")
    reserved = db.config["reserved"]
    text = "".join(v[0] for v in db.rows["test"])
    assert sha256(text.encode()).hexdigest() == reserved["order"]
    assert summary["count"] == len(text) == 2048
    item = [
        dict(char=c, formula=raw, catalog=c in ORDER, stages={}) for c, raw, _ in db.rows["test"]
    ]
    images = []
    counts = {}
    credits = []
    for ix, style in enumerate(STYLES):
        folder = root / (NAME + "-test") / style
        assert summary["source"][NAME + "/" + style] == hash_of(folder / "report.json")
        check = read(folder / "report.json")
        assert check["manifest"] == hash_of(folder / "manifest.json")
        assert check["scores"] == hash_of(folder / "scores.npz")
        book = read(folder / "manifest.json")
        query, _, guide, record = predictions(root, "test", style)
        assert "".join(query["chars"]) == book["chars"] == text
        assert record["sha"] == book["guide"]
        valid, printed = draws(folder, book, NAME)
        assert valid.all()
        truth = db.ink("test")[:, ix, :, :, 0]
        stacks = np.stack([truth, guide, printed], 1) >= 128
        images.append(stacks)
        stats = counts[style] = {}
        with np.load(folder / "scores.npz") as arrays:
            for j, engine in enumerate(["tree", NAME], 1):
                total = Counter()
                n_missing = Counter()
                for k, r in enumerate(item):
                    errors = sites(stacks[k, j], stacks[k, 0])
                    flags = {e for e, _, _ in errors}
                    assert flags == {e for e in ISSUES if arrays[engine + "_" + e][k]}, (
                        style,
                        r,
                        flags,
                    )
                    total.update(flags)
                    n_missing.update(e for e, _, _ in errors)
                    right = arrays[engine + "_right"][k]
                    assert bool(np.isfinite(right)) == r["catalog"]
                    record = dict(
                        iou=round(10000 * float(arrays[engine + "_iou"][k])),
                        matches=int(right) if np.isfinite(right) else None,
                        points=[[ISSUES.index(e), x, y] for e, x, y in errors],
                    )
                    if j == 2:
                        record["traced"] = book["notes"][k]["traced"]
                    r["stages"].setdefault(style, []).append(record)
                stats[engine] = dict(glyphs=total, sites=n_missing)
                print(style, engine, total, n_missing, flush=True)
        if not ix:
            for name in sorted(folder.glob("*.txt")):
                credits.append(name.name + "\n" + name.read_text())
    report = dict(
        reserved=reserved,
        characters=item,
        counts=counts,
        sources=summary["source"],
        methods=["tree", NAME],
        faces=list(STYLES),
        credit=credits,
        kinds=list(ISSUES),
    )
    return report, np.stack(images)


def compress(x):
    # Encode scanline changes, resetting the prediction on every new mask.
    xor = x.copy()
    xor[..., 1:, :] ^= x[..., :-1, :]
    raw = np.packbits(xor, axis=-1, bitorder="little").tobytes()
    assert np.array_equal(
        np.bitwise_xor.accumulate(
            np.unpackbits(np.frombuffer(raw, np.uint8), bitorder="little").reshape(x.shape), axis=-2
        ),
        x,
    )
    return raw


def build(root, out):
    obj, images = prepare(root)
    dest = root / "recheck.json"
    dest.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    raw = compress(images)
    packed = zlib.compress(raw, 9)
    (root / "recheck.bin").write_bytes(packed)
    print("binary", len(packed), flush=True)
    ledger = dict(
        counts=obj["counts"],
        sources=obj["sources"],
        reserved=obj["reserved"],
        contents=hash_of(dest),
        binary=sha256(packed).hexdigest(),
    )
    (root / "recheck-summary.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1) + "\n"
    )
    if out:
        render(root, out)


def render(root, out):
    src = root / "recheck.json"
    data = root / "recheck.bin"
    ledger = read(root / "recheck-summary.json")
    assert ledger["contents"] == hash_of(src) and ledger["binary"] == hash_of(data)

    def encoded(x):
        return b64encode(x).decode("ascii")

    html = (HERE / "web/recheck.html").read_text()
    for mark, body in [
        ("/*CSS*/", stylesheet()),
        ("/*JSON*/", encoded(zlib.compress(src.read_bytes(), 9))),
        ("/*BITS*/", encoded(data.read_bytes())),
    ]:
        assert html.count(mark) == 1
        html = html.replace(mark, body)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(row.rstrip() for row in html.splitlines()) + "\n")
    print(out, out.stat().st_size, hash_of(out))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT / "reserve")
    p.add_argument("--out", type=Path, default=Path("presets/ink-lab/recheck.html"))
    p.add_argument("--prepare", action="store_true")
    p.add_argument("--reuse", action="store_true")
    a = p.parse_args()
    if a.reuse:
        render(a.root, a.out)
    else:
        build(a.root, None if a.prepare else a.out)

"""Offline grass-crown experiment on the Mincho Fit-Gap reference tiles."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from crown_report import EXAMPLES, report
from PIL import Image

CUTS = tuple(range(22, 51, 4))
CONTINUOUS = "u8279-03"
SPLIT = "ufa5e-03"
GRASS = (CONTINUOUS, SPLIT, "ufa5d-03")
CONTROLS = (
    "u25ad7-03",
    "u5b80-03",
    "u5c71-03",
    "u7a74-03",
    "u96e8-03",
    "u9adf-03",
    "u7f52-03",
    "u4ea0-03",
    "u65e5-03",
    "u5927-03",
    "u5196-03",
)
# Adversarial examples from the exploratory scan. Count separately from controls.
LOOKALIKES = "梵禁楚彗慧共井革其甚昔甘典冓冊曲世卅廿巷黄"


@dataclass(frozen=True)
class Crown:
    name: str
    bar: int
    separated: bool


def detect(ink):
    """Look for a wide crossbar traversed by two central uprights at 128 px."""
    mask = ink > 102
    widths = mask[:32].sum(axis=1)
    bars = np.flatnonzero(widths >= 92)
    if not len(bars):
        return None
    y = int(bars[0])
    if y < 12 or y > 28:
        return None
    bar = mask[y]
    # A horizontal gap in the middle distinguishes the four-stroke form.
    if not (bar[18:56].all() and bar[72:110].all()):
        return None
    # Check the stems *through* the bar. The terminals of the horizontal
    # strokes can also protrude above it, but only on one side.
    stems = mask[y - 6 : y + 7].all(axis=0)
    edges = np.flatnonzero(np.diff(np.r_[False, stems, False]))
    runs = [(a, b) for a, b in edges.reshape(-1, 2) if b - a >= 3]
    if len(runs) != 2 or any(b - a > 15 for a, b in runs):
        return None
    left, right = ((a + b) / 2 for a, b in runs)
    if not (31 <= left <= 54 and 74 <= right <= 97):
        return None
    # A second glyph above the bar, or a full-width frame, is not a crown.
    if mask[: y - 6, :25].sum() + mask[: y - 6, 102:].sum() > 24:
        return None
    if mask[: y - 7, 55:73].sum() > 24:
        return None
    # 林 or 其 can have similar stems. Keep the hypothesis for measurement
    # but don't recommend it if either stem runs straight into the next part.
    separated = all(
        (~mask[y + 6 : y + 22, center - 1 : center + 2].any(axis=1)).any()
        for center in (int(left), int(right))
    )
    return Crown(CONTINUOUS if bar[56:72].all() else SPLIT, y, separated)


def part(entry):
    fields = entry.split(":")
    return fields[7] if len(fields) >= 8 and fields[0] == "99" else ""


def unwrap(raw, deps):
    """Only identity aliases may be flattened. Preserve stretching and version pins."""
    seen = set()
    while re.fullmatch(r"99:0:0:0:0:200:200:[^:$]+(?::0:0:0)?", raw):
        name = part(raw)
        if name not in deps or name in seen:
            break
        seen.add(name)
        raw = deps[name]
    return raw


class Corpus:
    def __init__(self, data):
        self.data = data
        meta = json.loads((data / "meta.json").read_text())
        sprite = meta["sprite"]
        if (
            meta["style"],
            sprite["tile_size"],
            sprite["cols"],
            sprite["pairs_per_sheet"],
        ) != ("mincho", 128, 4, 32):
            raise ValueError("expected paired 128 px Mincho reference tiles")
        self.preset = meta["build_info"]["preset"]
        self.index_hash = hashlib.sha256((data / "index.tsv").read_bytes()).hexdigest()
        with (data / "index.tsv").open() as f:
            self.rows = list(csv.DictReader(f, delimiter="\t"))
        if meta["total_rows"] != len(self.rows):
            raise ValueError("incomplete Fit-Gap index")
        step = sprite["detail_shard_size"]
        self.library = {}
        for start in range(0, len(self.rows), step):
            details = json.loads(
                (data / f"details/d{start // step:03d}.json").read_text()
            )
            chunk = self.rows[start : start + step]
            if len(details) != len(chunk):
                raise ValueError("incomplete detail shard")
            for row, detail in zip(chunk, details):
                if row["src"] != "0" or not row["kage"].startswith("jmj-"):
                    continue
                cp = int(row["cp"].split("_")[0].removeprefix("U+"), 16)
                if cp < 0x3400 or 0x1B001 <= cp <= 0x1B11E:
                    continue
                deps = {
                    d["name"]: d["kage"] for d in detail["direct_refs"] if d["found"]
                }
                deps.update(detail.get("nested_refs", {}))
                for name in (CONTINUOUS, SPLIT):
                    if (
                        name in deps
                        and self.library.setdefault(name, deps[name]) != deps[name]
                    ):
                        raise ValueError(f"conflicting definitions of {name}")
                raw = unwrap(detail["raw_kage"] or "", deps)
                row.update(base=cp, raw=raw, deps=deps, first=part(raw.split("$")[0]))
        self.ids = [i for i, row in enumerate(self.rows) if "base" in row]

    @staticmethod
    @lru_cache(maxsize=8)
    def sheet(data, i):
        with Image.open(data / f"sheets/s{i:04d}.png") as im:
            if im.size != (1024, 1024):
                raise ValueError("unexpected Fit-Gap sheet size")
            return 255 - np.asarray(im.convert("L"))

    def ink(self, i):
        y, x = i % 32 // 4 * 128, i % 4 * 256 + 128
        return self.sheet(self.data, i // 32)[y : y + 128, x : x + 128]

    def cases(self):
        """Ground truth comes only from the hidden definition, never from the search."""
        bases = {self.rows[i]["base"] for i in self.ids}
        seen = set()
        for i, row in enumerate(self.rows):
            if row["kage"].startswith("jgj-") and row["src"] == "1":
                yield i, "gj", None
                continue
            first = row.get("first", "")
            if "base" in row and chr(row["base"]) in LOOKALIKES:
                yield i, "lookalike", None
            elif first.startswith(CONTROLS):
                yield i, "control", None
            elif first.startswith(GRASS):
                group = "grass" if first.startswith(CONTINUOUS) else "split"
                entries = row["raw"].split("$")
                target = None
                if len(entries) == 2:
                    match = re.match(r"^u([0-9a-f]{4,5})(?:$|[-@])", part(entries[1]))
                    if match and int(match[1], 16) in bases:
                        target = int(match[1], 16)
                key = group, row["base"]
                if target is None or target == row["base"] or key in seen:
                    yield i, group + "-other", None
                else:
                    seen.add(key)
                    yield i, group, target


def descriptor(ink):
    ys = np.flatnonzero((ink > 102).any(axis=1))
    xs = np.flatnonzero((ink > 102).any(axis=0))
    if not len(xs):
        return np.zeros(1024, dtype=np.float32)
    core = ink[ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1]
    tile = Image.fromarray(core).resize((32, 32), Image.Resampling.BOX)
    v = np.asarray(tile, dtype=np.float32).ravel()
    return v / max(np.linalg.norm(v), 1e-6)


def eligible(query, candidate):
    # Do not let another IVS, an alias, or a definition that refers back to
    # the hidden character act as a donor. GJ definitions are never indexed.
    if "base" not in query:
        return True
    if candidate["base"] == query["base"] or candidate["raw"] == query["raw"]:
        return False
    for name, raw in candidate["deps"].items():
        if (
            name == query["kage"]
            or re.split("[-@]", name)[0] == f"u{query['base']:x}"
            or raw == query["raw"]
        ):
            return False
    return True


def rank(rows, ids, query, scores):
    """Take the strongest cut per donor, then the strongest variant per base."""
    best = scores.max(axis=0)
    count = min(32, len(ids))
    while True:
        threshold = np.partition(best, len(ids) - count)[len(ids) - count]
        pool = np.flatnonzero(best >= threshold)
        result = []
        seen = set()
        for j in pool[np.argsort(-best[pool], kind="stable")]:
            i = ids[j]
            donor = rows[i]
            cp = donor["base"]
            if cp in seen or not eligible(query, donor):
                continue
            seen.add(cp)
            result.append(
                {
                    "slot": i,
                    "donor": donor["kage"],
                    "char": chr(cp),
                    "score": float(best[j]),
                    "cut": CUTS[scores[:, j].argmax()],
                }
            )
            if len(result) == 6:
                return result
        if count == len(ids):
            return result
        count = min(count * 2, len(ids))


def search(corpus, examples_only=False):
    cases = {i: (group, target) for i, group, target in corpus.cases()}
    matrix = np.empty((len(corpus.ids), 1024), dtype=np.float32)
    queries = []
    index = 0
    # Scan in sheet order. The detector sees only the right-hand reference.
    for i, row in enumerate(corpus.rows):
        if "base" not in row and i not in cases:
            continue
        ink = corpus.ink(i)
        if "base" in row:
            matrix[index] = descriptor(ink)
            index += 1
        if examples_only and row["kage"] not in EXAMPLES:
            continue
        crown = detect(ink)
        if i not in cases and not crown:
            continue
        group, target = cases.get(i, ("unknown", None))
        item = {
            "id": row["kage"],
            "slot": i,
            "group": group,
            "target": chr(target) if target else None,
            "cp": row["cp"],
            "crown": crown.name if crown else None,
            "bar": crown.bar if crown else None,
            "separated": crown.separated if crown else False,
            "choices": [],
        }
        queries.append(item)
    pending = [
        r
        for r in queries
        if r["crown"] and r["group"] in ("grass", "split", "gj", "control", "lookalike")
    ]
    for start in range(0, len(pending), 32):
        batch = pending[start : start + 32]
        crops = np.stack(
            [
                descriptor(ink[y:])
                for r in batch
                for ink in [corpus.ink(r["slot"])]
                for y in CUTS
            ]
        )
        sim = (crops @ matrix.T).reshape(len(batch), len(CUTS), -1)
        for item, scores in zip(batch, sim):
            item["choices"] = rank(
                corpus.rows, corpus.ids, corpus.rows[item["slot"]], scores
            )
    return queries


def job(corpus, item):
    choice = item["choices"][0]
    donor = corpus.rows[choice["slot"]]
    deps = dict(donor["deps"])
    deps[choice["donor"]] = donor["raw"]
    deps[item["crown"]] = corpus.library[item["crown"]]
    return {
        "id": item["id"],
        "prior": item.get("prior"),
        "ink": corpus.ink(item["slot"]).ravel().tolist(),
        "crown": item["crown"],
        "bar": item["bar"],
        "cut": choice["cut"],
        "body": choice["donor"],
        "deps": deps,
    }


def fit_all(corpus, queries, fitter, out):
    """Send only reference pixels, placements and donor definitions to Rust."""
    pending = [r for r in queries if r["choices"]]
    with (
        tempfile.TemporaryFile(mode="w+") as inputs,
        tempfile.TemporaryFile(mode="w+") as outputs,
    ):
        for item in pending:
            print(json.dumps(job(corpus, item)), file=inputs)
        inputs.seek(0)
        subprocess.run([fitter], stdin=inputs, stdout=outputs, check=True)
        inputs.seek(0)
        outputs.seek(0)
        for item in pending:
            result = json.loads(outputs.readline())
            if result["id"] != item["id"]:
                raise ValueError("unexpected fit result order")
            item["fit"] = result["fit"]
            item["deps"] = json.loads(inputs.readline())["deps"]
        if outputs.readline():
            raise ValueError("unexpected extra fit result")
    with (out / "cases.jsonl").open("w") as f:
        for item in queries:
            print(json.dumps(item, ensure_ascii=False), file=f)


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("site/public/fit-gap/data"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--fitter", type=Path, default=Path("target/release/examples/crown_fit")
    )
    parser.add_argument(
        "--examples-only",
        action="store_true",
        help="just the three GJ regression examples",
    )
    args = parser.parse_args()
    if not args.fitter.is_file():
        parser.error("build the native crown_fit example first")
    args.out.mkdir(parents=True, exist_ok=True)
    c = Corpus(args.data)
    rows = search(c, args.examples_only)
    if args.examples_only and len(rows) != 3:
        raise ValueError("missing GJ regression example")
    print(
        f"Searching {len(c.ids)} MJ shapes, fitting {sum(bool(r['choices']) for r in rows)} proposals",
        flush=True,
    )
    fit_all(c, rows, args.fitter.resolve(), args.out)
    manifest = {
        "preset": c.preset,
        "index_sha256": c.index_hash,
        "donors": len(c.ids),
        "bases": len({c.rows[i]["base"] for i in c.ids}),
        "cuts": CUTS,
        "examples_only": args.examples_only,
    }
    (args.out / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    report(args.out)


if __name__ == "__main__":
    main()

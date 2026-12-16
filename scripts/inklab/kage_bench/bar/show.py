"""Bundle the live Rust renderer with the actual unhinted font outlines.

No teacher contours, raw font programs or reference bitmaps in the exhibit.
The stored impressions are from the two generated designs only. Spot-check
their glyph and selector keys, shape and unmodified matching policy first.
"""

import argparse
import base64
import gzip
from collections import Counter
from hashlib import sha256
from pathlib import Path

from sources import hash_of

from ..wasm_sources import notices
from . import FACES, HOME, pack, read, require, stream

WEB = Path(__file__).with_name("web")
ENGINES = ("freetype", "chromium", "firefox", "webkit")
INK = ("original", "median", "joint")
DISPLAY = ("ttf", "stem-grid", "otf", "auto")
CLOSED = "jmj-013151"


def settings(batch):
    """A condition means a single root, cut, rasterizer, mode and size.
    An event additionally distinguishes areas, thresholds and ink/white.
    Never count one loss three times in the condition count.
    """
    c = Counter()
    for series in batch.values():
        for rec in series:
            c["pairs"] += 1
            c["different"] += int(bool(rec["changed"]))
            directions = set()
            for level, kind, _, side in rec["events"]:
                require(
                    level in (64, 102, 140)
                    and kind in ("white", "ink")
                    and side in ("lost", "gained"),
                    "unknown event",
                )
                c[kind + "_" + side] += 1
                directions.add(side)
            c["loss"] += int("lost" in directions)
            c["gain"] += int("gained" in directions)
            c["both"] += int(len(directions) == 2)
    return dict(sorted(c.items()))


def small(b, policy, pilot):
    samples = {}
    totals = {}
    individual = {}
    across = {}
    for face in FACES:
        for engine in ENGINES:
            tag = face + "-" + engine
            p = HOME / "checks" / (tag + ".json")
            if pilot and not p.exists():
                continue
            run = read(p)
            image = HOME / "checks" / (tag + "-pixels.json")
            require(
                hash_of(image) == run["pixels"]
                and run["policy"] == policy["plans"][face],
                "wrong raster files",
            )
            pix = read(image)
            need = {
                name + "/" + label
                for name in policy["chosen"]
                for label in (*DISPLAY, "default")
                if label != "default" or engine == "freetype"
            }
            require(set(pix) == set(run["samples"]) == need, "missing comparison")
            summary = settings(run["samples"])
            require(
                all(summary.get(k, 0) == v for k, v in run["findings"].items()),
                "wrong sums",
            )
            totals[tag] = {
                "version": run["version"],
                "statistics": summary,
                "digest": hash_of(p),
            }
            for name in policy["chosen"]:
                group = {
                    k: v for k, v in run["samples"].items() if k.startswith(name + "/")
                }
                individual.setdefault(name, {})[tag] = settings(group)
                for key, value in group.items():
                    label = key.split("/")[1]
                    address = f"{name}/{face}/{engine}/{label}"
                    require(
                        [rec["size"] for rec in value] == list(range(9, 19)),
                        "missing size",
                    )
                    rows = []
                    for row, ink in zip(value, pix[key], strict=True):
                        edge = row["size"] + 6
                        require(
                            len(ink) == 2
                            and all(
                                len(f) == edge and all(len(line) == edge for line in f)
                                for f in ink
                            ),
                            "wrong canvas",
                        )
                        raw = [bytes(i for line in f for i in line) for f in ink]
                        require(
                            sum(abs(i - j) for i, j in zip(*raw, strict=True))
                            == row["changed"],
                            "different impression",
                        )
                        rows.append(
                            [base64.b64encode(a).decode("ascii") for a in raw]
                            + [row["events"]]
                        )
                        across[address + "/" + str(row["size"])] = [row]
                    samples[address] = rows
    b["small"] = samples
    b["devices"] = totals
    return {"devices": totals, "cases": individual, "total": settings(across)}


def controls(data, policy):
    """Join each rule to the exact same pixel reference, never rescale."""
    from .comparison import CONTROL, outcomes

    report = read(CONTROL / "comparison.json")
    require(
        set(report["names"]) == set(policy["chosen"]), "different selected characters"
    )
    control = read(CONTROL / "reasons.json")
    require(control["source"] == hash_of(HOME / "plans/reasons.json"), "stale control")
    combined = {}
    fixed = {}
    samples = {}
    for face in FACES:
        for engine in ENGINES:
            tag = face + "-" + engine
            path = HOME / "checks-constant" / (tag + "-pixels.json")
            meta = read(path.with_name(tag + ".json"))
            left, right = report["inputs"][tag]["hashes"]
            require(
                left == hash_of(path) == meta["pixels"]
                and right == hash_of(HOME / "checks" / (tag + "-pixels.json"))
                and meta["policy"] == hash_of(CONTROL / (face + ".json"))
                and meta["version"] == data["devices"][tag]["version"],
                "different renderings",
            )
            for k, bitmaps in read(path).items():
                name, mode = k.split("/")
                key = f"{name}/{face}/{engine}/{mode}"
                fixed[key] = meta["samples"][k]
                orig = data["small"][key]
                other = []
                chosen = []
                for i, (frames, (old, new, events), row) in enumerate(
                    zip(bitmaps, orig, fixed[key], strict=True)
                ):
                    src, middle = [
                        bytes(v for line in pix for v in line) for pix in frames
                    ]
                    require(
                        base64.b64decode(old) == src
                        and row["size"] == i + 9
                        and len(middle) == (i + 15) ** 2
                        and sum(abs(a - b) for a, b in zip(src, middle, strict=True))
                        == row["changed"],
                        "changed source",
                    )
                    v = base64.b64encode(middle).decode("ascii")
                    changed = outcomes(row["events"], events)
                    other.append({"changed": v != new, "events": changed})
                    chosen.append([v, row["events"], changed])
                combined[key] = other
                samples[key] = chosen
    require(data["small"].keys() == samples.keys(), "missing control")
    for k, w in [("fixedVsOld", fixed), ("learnedVsFixed", combined)]:
        require(settings(w) == report["paired"][k]["all"], "changed counts")
    data["controls"] = samples
    data["controlCounts"] = {k: v["all"] for k, v in report["paired"].items()}


def figures(repo, pilot=False, paired=False):
    plans = HOME / "plans"
    policy = read(plans / "reasons.json")
    recorded = repo / "crates/moji-kage-engine/src/finish/crossbar.json"
    require(policy["model"] == hash_of(recorded), "stale weights")
    drawings = {}
    for d in stream(HOME / "drafts.jsonl"):
        require(
            set(d["deps"]) == set(d["resolved"])
            and all(n == v for n, v in d["resolved"].items()),
            "missing exact reference",
        )
        n = d["name"]
        drawings[n] = {
            "kage": d["kage"],
            "deps": d["deps"],
            "tests": {},
            "reasons": policy["decision"].get(n, ["closed"]),
        }
    require(
        set(drawings) == set(policy["decision"]) | {CLOSED} and len(drawings) == 34,
        "wrong trial list",
    )
    for face in FACES:
        require(
            hash_of(plans / (face + ".json")) == policy["plans"][face],
            "stale selection",
        )
        for fmt in ("ttf", "otf"):
            for v in ("MJ", "GJ"):
                proof = read(HOME / f"proofs/{face}-{fmt}-{v}.json")
                require(
                    (proof["face"], proof["form"], proof["volume"]) == (face, fmt, v),
                    "mixed reports",
                )
                require(proof["pen"] == policy["model"], "wrong proposal model")
                for name, item in proof["details"].items():
                    draw = drawings[name]
                    require(
                        draw.setdefault("code", item["key"][1]) == item["key"][1],
                        "wrong IVS",
                    )
                    tag = face + "/" + fmt
                    require(tag not in draw["tests"], "duplicate")
                    rings = [item["ink"][s] for s in INK]
                    for units, _, path in rings:
                        require(
                            units in (1000, 2048) and path.startswith("M"),
                            "wrong outline",
                        )
                    draw["tests"][tag] = {
                        "ink": rings,
                        "measure": {
                            k: [t[s] for s in INK] for k, t in item["measure"].items()
                        },
                        "audit": {
                            size: [
                                len(e["base"]),
                                *(len(e[s]["alerts"]) for s in INK[1:]),
                            ]
                            for size, e in item["audit"].items()
                        },
                    }
    require(all(len(g["tests"]) == 6 for g in drawings.values()), "missing weight")
    data = {
        "format": 1,
        "cases": drawings,
        "eligible": policy["chosen"],
        "limit": policy["passage"],
    }
    summary = small(data, policy, pilot)
    if paired:
        controls(data, policy)
    return data, summary


def safe(obj):
    return (
        pack(obj)
        .replace("<", r"\u003c")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def package(repo, dump, out, pilot=False, paired=False):
    data, summary = figures(repo, pilot, paired)
    raw = pack(data).encode()
    props = {
        "proof": sha256(raw).hexdigest(),
        "licenses": notices(read(HOME / "meta.json"), repo, dump),
        "studio": "https://moji.sorane.dev/kage-editor/",
    }
    inline = {}
    for key, b in (
        ("engine", (HOME / "open.wasm").read_bytes()),
        ("marks", gzip.compress(raw, compresslevel=9, mtime=0)),
    ):
        require(not any(f in b for f in (b"/home/", b"/tmp/")), "remap build paths")
        props[key] = {
            "file": key + ".bin",
            "size": len(b),
            "hash": sha256(b).hexdigest(),
        }
        inline[key] = base64.b64encode(b).decode("ascii")
    html = (WEB / "index.html").read_text()
    for k, v in [
        ("/*STYLE*/", (WEB / "serif.css").read_text()),
        ("/*PROGRAM*/", (WEB / "serif.js").read_text()),
        ("/*SPEC*/", safe(props)),
        ("/*INLINE*/", safe(inline)),
    ]:
        require(
            html.count(k) == 1 and "</script" not in v.lower() and "/home/" not in v,
            "bad template " + k,
        )
        html = html.replace(k, v)
    require(len(html.encode()) < 8 * 1024**2, "unexpected size")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    if not pilot:
        (out.parent / "browser.json").write_text(pack(summary) + "\n")
    print(hash_of(out), out.stat().st_size, summary["total"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("dump", type=Path)
    parser.add_argument("--out", type=Path, default=HOME / "export/serif.html")
    parser.add_argument(
        "--pilot",
        action="store_true",
        help="allow unfinished small-size tests for local previews only",
    )
    parser.add_argument(
        "--paired",
        action="store_true",
        help="include the full-font fixed counterfactual after constant-check",
    )
    a = parser.parse_args()
    package(a.repo, a.dump, a.out, a.pilot, a.paired)

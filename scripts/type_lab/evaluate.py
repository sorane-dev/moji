"""End-to-end paired tests, with the hand-selected examples reported separately."""

import argparse
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from statistics import fmean, median
from zipfile import ZipFile

import numpy as np
from prepare import EXE, HERE, LAB, ROOT, SPECIMENS, digest
from report import aggregate, compare, summarize

PRESETS = ROOT / "presets/type-lab"
REGULAR = ["NotoSerifCJK-Regular", "NotoSansCJK-Regular"]
WEIGHTS = {"NotoSerifCJK-Medium", "NotoSansCJK-Medium"}
METRICS = (
    "ink",
    "center",
    "span",
    "gap",
    "topology",
    "horizontal",
    "vertical",
    "entry",
    "middle",
    "exit",
    "gray25",
    "iou",
)


def summarize_group(records, ablations=False):
    stats = aggregate([r for _, r in records])
    result = {"cases": stats["n"], "characters": len({c for c, _ in records})}
    methods = (
        list(records[0][1]) if ablations else ("standard", "probes", "sampled", "flow")
    )
    for name in methods:
        result[name] = {k: stats[name][k] for k in METRICS}
    result["wins_over_sampled"] = stats["wins_sampled"]
    return result


def paired(records, baseline):
    # Draw complete character blocks; the same kanji in two weights does not
    # count as two independent draws. Use ratios of sums for incomplete coverage.
    groups = defaultdict(list)
    for c, r in records:
        groups[c].append(
            [
                r[baseline][k] - r["flow"][k]
                for k in ("ink", "center", "span", "gap", "topology")
            ]
        )
    totals = np.asarray(
        [[len(block), *np.sum(block, axis=0)] for block in groups.values()]
    )
    rng = np.random.default_rng(1456)
    sampled = np.concatenate(
        [
            totals[rng.integers(0, len(totals), size=(100, len(totals)))].sum(axis=1)
            for _ in range(20)
        ]
    )
    differences = sampled[:, 1:] / sampled[:, :1]
    return {
        k: [round(float(v), 5) for v in np.quantile(col, [0.025, 0.975])]
        for k, col in zip(("ink", "center", "span", "gap", "topology"), differences.T)
    }


def grouping(face):
    if face.startswith("BIZUD"):
        return "held_family"
    if face in WEIGHTS:
        return "held_weight"
    return "training_faces"


def analyze(out):
    full = summarize(out)
    (out / "summary.json").write_text(json.dumps(full, indent=2) + "\n")
    groups = defaultdict(list)
    all_cases = []
    for file in sorted(out.glob("*.jsonl")):
        face = file.stem
        for line in file.open():
            c, n, target, counts, methods = json.loads(line)
            r = {k: compare(v, target, counts) for k, v in methods.items()}
            all_cases.append((c, r))
            if c in SPECIMENS:
                groups["specimens"].append((c, r))
                continue
            groups["random"].append((c, r))
            groups[grouping(face)].append((c, r))
            if face.endswith("-Regular"):
                groups["regular"].append((c, r))
            if n >= 20:
                groups["dense"].append((c, r))
    results = {"all": summarize_group(all_cases, True)}
    for name, rows in groups.items():
        results[name] = summarize_group(rows, name in ("random", "held_family"))
        if name in ("random", "held_family"):
            for base in ("probes", "sampled"):
                results[name]["paired_95_" + base] = paired(rows, base)
    return results


def optics(args, extra=False):
    root = args.root
    files = json.loads((HERE / "fonts.json").read_text())
    fonts = [
        root / "sources/fonts" / name
        for name in files
        if name.endswith((".ttf", ".ttc"))
    ]
    if extra:
        fonts = [f for f in fonts if f.stem in REGULAR]
        name = "additional"
        common = set((root / "common.txt").read_text())
        chars = "".join(c for c in (root / "jis.txt").read_text() if c not in common)
        (root / "additional.txt").write_text(chars)
    else:
        name = "test"
    out = root / ("score-" + name)
    if not args.reuse:
        for path in fonts:
            if digest(path) != files[str(path.relative_to(root / "sources/fonts"))]:
                raise ValueError(f"unexpected font version {path}")
        command = [
            EXE,
            "score",
            "--chars",
            root / f"{name}.txt",
            "--dict",
            root / "dictionary.json",
            "--model",
            args.preset / "optics.safetensors",
            "--out",
            out,
        ]
        if not extra:
            command.append("--ablate")
        subprocess.run([*command, *fonts], check=True)
    expected = {f.stem for f in fonts}
    if expected != {f.stem for f in out.glob("*.jsonl")}:
        raise ValueError("unexpected score files")
    stats = analyze(out)
    if extra:
        return stats["all"]
    return stats


def external(args):
    """Confirm transfer to four further faces after freezing the generator."""
    root = args.root
    files = json.loads((HERE / "external.json").read_text())
    fonts = defaultdict(list)
    for name, sha in files.items():
        path = root / "sources/external" / name
        if digest(path) != sha:
            raise ValueError(f"unknown external file {name}")
        if path.suffix == ".ttf":
            meta = (path.parent / "METADATA.pb").read_text()
            key = "mincho" if 'category: "SERIF"' in meta else "gothic"
            fonts[key].append(path)
    common = set((root / "common.txt").read_text())
    more = "".join(c for c in (root / "jis.txt").read_text() if c not in common)
    core = "".join(c for c in (root / "test.txt").read_text() if c not in SPECIMENS)
    queries = root / "external.txt"
    queries.write_text(core + more)
    out = root / "score-external"
    if not args.reuse:
        for cls, paths in fonts.items():
            subprocess.run(
                [
                    EXE,
                    "score",
                    "--chars",
                    queries,
                    "--dict",
                    root / "dictionary.json",
                    "--model",
                    args.preset / "optics.safetensors",
                    "--out",
                    out,
                    "--genre",
                    cls,
                    *paths,
                ],
                check=True,
            )
    if {f.stem for fs in fonts.values() for f in fs} != {
        f.stem for f in out.glob("*.jsonl")
    }:
        raise ValueError("unexpected external score files")
    expected = set(core + more)
    core = set(core)
    groups = defaultdict(list)
    for file in sorted(out.glob("*.jsonl")):
        for line in file.open():
            c, _, target, counts, methods = json.loads(line)
            assert c in expected
            item = c, {k: compare(v, target, counts) for k, v in methods.items()}
            label = "random" if c in core else "additional"
            groups[label].append(item)
            groups[file.stem + "_" + label].append(item)
    report = {k: summarize_group(v) for k, v in groups.items()}
    for key in ("random", "additional"):
        report[key]["paired_95_sampled"] = paired(groups[key], "sampled")
    report["manifest"] = digest(HERE / "external.json")
    summarize(out)
    return report


def beyond(args):
    """Out-of-repertoire Japanese reference test. Never export IPAmj data."""
    root = args.root
    archive = root / "sources/ipamj-reference-font/ipamjm00601.zip"
    subprocess.run(
        [
            "python3",
            ROOT / "scripts/fetch_sources.py",
            "--out",
            root / "sources",
            "ipamj-reference-font",
        ],
        check=True,
    )
    ipa = archive.with_name("ipamjm.ttf")
    with ZipFile(archive) as z:
        (ttf,) = [f for f in z.namelist() if Path(f).name == "ipamjm.ttf"]
        ipa.write_bytes(z.read(ttf))
    excluded = root / "jis.txt"
    jis = set(excluded.read_text())
    queries = root / "non-jis.txt"
    chars = "".join(
        chr(i)
        for start, end in [(0x3400, 0x4DC0), (0x4E00, 0xA000)]
        for i in range(start, end)
        if chr(i) not in jis
    )
    queries.write_text(chars)
    out = root / "score-beyond"
    fonts = [root / "sources/fonts" / (name + ".ttc") for name in REGULAR]
    expected = json.loads((HERE / "fonts.json").read_text())
    if any(digest(f) != expected[f.name] for f in fonts):
        raise ValueError("unexpected reference font")
    for files, genre in ((fonts, []), ([ipa], ["--genre", "mincho"])):
        if not args.reuse:
            subprocess.run(
                [
                    EXE,
                    "score",
                    "--chars",
                    queries,
                    "--distinct-from",
                    excluded,
                    "--dict",
                    root / "dictionary.json",
                    "--model",
                    args.preset / "optics.safetensors",
                    "--out",
                    out,
                    *genre,
                    *files,
                ],
                check=True,
            )
    stats = {
        "queries": len(chars),
        "excluded": len(jis),
        "ipamj_archive": digest(archive),
    }
    expected = set(chars)
    for font in [ipa, *fonts]:
        data = []
        with (out / (font.stem + ".jsonl")).open() as rows:
            for line in rows:
                c, _, target, counts, methods = json.loads(line)
                assert c in expected
                data.append(
                    (c, {k: compare(v, target, counts) for k, v in methods.items()})
                )
        item = summarize_group(data)
        assert item["characters"] == item["cases"]
        item["paired_95_sampled"] = paired(data, "sampled")
        item["font"] = digest(font)
        stats[font.stem] = item
    return stats


def verify_layout(args):
    from layout import partition

    root = args.root
    pairs = root / "pairs.jsonl"
    if not pairs.exists():
        subprocess.run(
            [EXE, "pairs", "--dict", root / "dictionary.json", "--out", pairs],
            check=True,
        )
    rows = [json.loads(line) for line in pairs.open()]
    split = partition(rows, root)
    held = [r for r, k in zip(rows, split) if k == 2]
    ids = root / "held-ids.txt"
    ids.write_text("".join(r[1] + "\n" for r in held))
    out = root / "score-layout.jsonl"
    faces = REGULAR + [s.replace("Regular", "Bold") for s in REGULAR]
    if not args.reuse:
        subprocess.run(
            [
                EXE,
                "check-layout",
                "--dict",
                root / "dictionary.json",
                "--preset",
                args.preset,
                "--ids",
                ids,
                "--out",
                out,
                *faces,
            ],
            check=True,
        )
    seen = defaultdict(list)
    for line in out.open():
        face, seq, value = json.loads(line)
        seen[face].append((seq, value))
    stats = {}
    for face in faces:
        grouped = defaultdict(list)
        failures = []
        for (c, ids, _, _, truth), (name, result) in zip(held, seen[face], strict=True):
            assert name == ids
            if "Err" in result:
                failures.append([c, ids, result["Err"]])
                continue
            edges, first, last = result["Ok"]
            d = np.subtract(edges, truth)
            grouped["lr" if ids[0] == "⿰" else "tb"].append(
                (abs(d).mean(), abs(d[4] - d[1]), first, last)
            )
        summary = {"failed": failures}
        for name, values in grouped.items():
            edges, inside, start, end = zip(*values)
            summary[name] = {
                "n": len(edges),
                "edge_mae": round(fmean(edges), 4),
                "interval_mae": round(fmean(inside), 4),
                "before_negative": sum(x < 0 for x in start),
                "after_negative": sum(x < 0 for x in end),
                "below_four": sum(x < 4 for x in end),
                "median_gap": median(end),
                "minimum_gap": min(end),
            }
        stats[face] = summary
    return stats


def check_nested(args):
    """Stress test of invented combinations, separate from held-out real IDS."""
    import random

    rng = random.Random(20261214)
    sequences = set()
    while len(sequences) < 512:
        a, b, c, d = rng.sample(
            "木月日田心口言永山魚火竹岩雨青林艹明力中王土氵空石金", 4
        )
        op = rng.choice(("⿰", "⿱"))
        inner = "⿱" if op == "⿰" else "⿰"
        choices = [
            f"{op}{a}{inner}{b}{c}",
            f"{op}{inner}{a}{b}{c}",
            f"{op}{inner}{a}{b}{inner}{c}{d}",
            f"{op}{a}{inner}{b}{op}{c}{d}",
        ]
        sequences.add(rng.choice(choices))
    ids = args.root / "nested-ids.txt"
    ids.write_text("".join(q + "\n" for q in sorted(sequences)))
    out = args.root / "score-nested.jsonl"
    faces = REGULAR + [s.replace("Regular", "Bold") for s in REGULAR]
    if not args.reuse:
        subprocess.run(
            [
                EXE,
                "check-layout",
                "--dict",
                args.root / "dictionary.json",
                "--preset",
                args.preset,
                "--ids",
                ids,
                "--out",
                out,
                *faces,
            ],
            check=True,
        )
    rows = defaultdict(dict)
    for line in out.open():
        face, seq, result = json.loads(line)
        rows[face][seq] = result
    summary = {}
    for face in faces:
        assert set(rows[face]) == sequences
        good = [r["Ok"] for r in rows[face].values() if "Ok" in r]
        summary[face] = {
            "n": len(good),
            "failed": [[s, r["Err"]] for s, r in rows[face].items() if "Err" in r],
            "before_negative": sum(x[1] < 0 for x in good),
            "after_negative": sum(x[2] < 0 for x in good),
            "below_four": sum(x[2] < 4 for x in good),
            "minimum_gap": min(x[2] for x in good),
            "median_gap": median(x[2] for x in good),
            "review": [
                s for s, r in rows[face].items() if "Ok" in r and r["Ok"][2] < 4
            ],
        }
    return summary


def main(args):
    report = {
        "model": digest(args.preset / "optics.safetensors"),
        "layout_model": digest(args.preset / "layout.safetensors"),
        "dictionary": digest(args.root / "dictionary.json"),
        "profiles": digest(args.preset / "profiles.json"),
        "test": digest(args.root / "test.txt"),
    }
    for task in args.tasks:
        if task == "layout":
            report["layout"] = verify_layout(args)
        elif task == "nested":
            report["nested"] = check_nested(args)
        elif task == "external":
            report["external"] = external(args)
        elif task == "beyond":
            report["beyond"] = beyond(args)
        else:
            report[task] = optics(args, extra=task == "additional")
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        print(task, "done", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=LAB)
    p.add_argument("--preset", type=Path, default=PRESETS)
    p.add_argument("--out", type=Path, default=LAB / "results.json")
    p.add_argument(
        "--reuse",
        action="store_true",
        help="Only recalculate reports from the same run",
    )
    p.add_argument(
        "--tasks",
        nargs="+",
        choices=["optics", "additional", "layout", "nested", "external", "beyond"],
        default=["optics", "additional", "layout", "nested"],
    )
    main(p.parse_args())

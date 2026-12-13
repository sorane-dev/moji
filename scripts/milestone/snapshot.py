"""Generate comparable cohorts, offline diagnostics and a compact public index."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from mixed import MODES

VERSION = "2026-12-14.1"
LABELS = {
    "all": "全件",
    "ipa": "IPAmj 全体",
    "x0213": "JIS X 0213 全体",
    "jis": "JIS 漢字",
    "han": "その他の漢字",
    "ivs": "異体字セレクタ付き",
    "kana": "MJ 変体仮名",
    "layout": "記号・その他",
    "additional": "GJ 全体",
    "gj": "GJ 明朝体",
    "recorded": "GJ 変体仮名（記載あり）",
    "visual": "GJ 崩し字の目視候補",
    "ai": "GJ 自動導出",
    "complex": "65 画以上",
    "noto": "Noto 対応",
}
INDEX = [
    "ref",
    "kage",
    "cp",
    "jis",
    "gid",
    "route",
    "method",
    "strokes",
    "level",
    "kind",
    "original_error",
]
METRICS = [
    mode + "_" + f
    for mode in MODES
    for f in ("ipa", "noto", "gap", "s16", "s24", "s48")
]
FIELDS = INDEX + METRICS


def read(root, folder, limit):
    for i in range(limit):
        with (root / folder / f"{i:03}.csv").open() as f:
            yield from csv.DictReader(f)


def cohorts(r):
    yield "all"
    yield "ipa" if r["source"] == "IPA" else "additional"
    yield r["route"]
    if r["jis"]:
        yield "x0213"
    if r["kind"].startswith("ai_"):
        yield "ai"
    if r["noto_gid"]:
        yield "noto"
    if int(r["strokes"]) > 64:
        yield "complex"


def mean(v):
    return float(np.mean(v)) if len(v) else None


def summarize(rows, local):
    result = {"n": len(rows), "methods": dict(Counter(r["method"] for r in rows))}
    for field in ["ipa", "noto", "s16", "s24", "s48", "gap"]:
        common = [r for r in rows if r["original_" + field]]
        result[field] = {
            "n": len(common),
            **{k: mean([float(r[k + "_" + field]) for r in common]) for k in MODES},
        }
        available = [r for r in rows if r["selected_" + field]]
        a = np.array([float(r["selected_" + field]) for r in available])
        b = np.array([float(r["standard_" + field]) for r in available])
        result["pair_" + field] = {
            "n": len(a),
            "standard": mean(b),
            "selected": mean(a),
            "up": int((a > b).sum()),
            "down": int((a < b).sum()),
            "equal": int((a == b).sum()),
            "nonzero": int((a > 0).sum()),
            "old_nonzero": int((b > 0).sum()),
            "p10": float(np.percentile(a, 10)) if len(a) else None,
        }
    stats = {}
    for r in rows:
        for k, v in local[int(r["index"])].items():
            if k != "index":
                stats[k] = stats.get(k, 0.0) + float(v)
    for k, total in stats.items():
        if not k.endswith("_count"):
            n = stats[k.split("_")[0] + "_count"]
            stats[k] = total / n if n else None
    result["landmarks"] = stats
    result["errors"] = sum(bool(r["original_error"]) for r in rows)
    return result


def pack_metrics(row):
    """Keep the sign of a change even when both scores round to the same value."""
    values = {
        k: None
        if not row[k]
        else int(row[k])
        if k.endswith("_gap")
        else round(float(row[k]) * 100000)
        for k in METRICS
    }
    for field in ("ipa", "noto", "s16", "s24", "s48"):
        a, b = "standard_" + field, "selected_" + field
        if values[a] == values[b] and row[a] and row[b] and row[a] != row[b]:
            values[a] = float(row[a]) * 100000
            values[b] = float(row[b]) * 100000
    return values.values()


def freeze(root, limit=275):
    rows = list(read(root, "scores", limit))
    local = list(read(root, "local", limit))
    bygroup = {k: [] for k in LABELS}
    assert len(rows) == len(local)
    for i, r in enumerate(rows):
        assert int(r["index"]) == i and r["index"] == local[i]["index"]
        if r["active"] == "True":
            for group in cohorts(r):
                bygroup[group].append(r)
    if limit == 275:
        assert len(rows) == 70204 and len({r["kage"] for r in rows}) == 70204
        assert [len(bygroup[k]) for k in LABELS] == [
            70203,
            60783,
            11193,
            10050,
            42555,
            6236,
            286,
            1656,
            9420,
            9259,
            7,
            154,
            2706,
            12,
            26765,
        ]
    summary = {k: summarize(group, local) for k, group in bygroup.items() if group}
    for label, item in summary.items():
        print(
            label,
            item["n"],
            *[
                f"{item['pair_' + f]['selected']:.5f}"
                if item["pair_" + f]["n"]
                else "-"
                for f in ("ipa", "noto", "s16", "s24", "s48")
            ],
            item["pair_ipa"]["up"],
            item["pair_gap"]["up"],
        )
    for mode in ("site", "public"):
        folder = root / mode
        folder.mkdir(exist_ok=True)
        (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        (folder / "index.html").write_text(
            Path(__file__).with_name("mixed.html").read_text()
        )
        with (folder / "data.js").open("w") as out:
            out.write(
                "const meta="
                + json.dumps(
                    {
                        "local": mode == "site",
                        "version": VERSION,
                        "groups": LABELS,
                        "keys": FIELDS,
                    },
                    ensure_ascii=False,
                )
                + ", records=[\n"
            )
            for r in rows:
                values = [r[k] for k in INDEX[:-1]] + [int(bool(r["original_error"]))]
                values.extend(pack_metrics(r))
                out.write(json.dumps(values, separators=(",", ":")) + ",\n")
            out.write("];\n")
    with (root / "site/comparison.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[*rows[0], *list(local[0])[1:]])
        w.writeheader()
        for a, b in zip(rows, local):
            w.writerow(a | b)


if __name__ == "__main__":
    freeze(Path(sys.argv[1]), *map(int, sys.argv[2:]))

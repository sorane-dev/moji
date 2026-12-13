"""Join score shards, requiring paired comparisons on identical glyph sets."""

import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from score import ENGINES, jis_cells

KINDS = (
    "ai_jgj_high",
    "ai_jgj_review",
    "ivs_post_jmj",
    "ivs_u_fallback",
    "post_jgj",
    "post_jmj",
    "ucp_fallback",
)
LABELS = {
    "all": "全体",
    "ipa": "IPAmj",
    "mj": "MJ名で対応",
    "ivs": "異体字セレクタ付き",
    "kanji": "JIS漢字",
    "jis": "JIS X 0213",
    "1": "第1水準",
    "2": "第2水準",
    "3": "第3水準",
    "4": "第4水準",
    "0": "JIS非漢字",
    "other": "JIS直接対応外のIPAmj",
    "kana": "変体仮名",
    "complex": "IPAmj 25画以上",
    "gj": "GJ",
    "old": "GJ 既存定義",
    "ai": "GJ 自動導出",
    "review": "GJ 自動導出・要確認",
}


def groups(r):
    yield "all"
    if r["source"] == "GJ":
        yield "gj"
        yield "ai" if r["kind"].startswith("ai") else "old"
        if r["kind"] == "ai_jgj_review":
            yield "review"
    else:
        yield "ipa"
        if r["kind"].endswith("post_jmj"):
            yield "mj"
        if "_" in r["cp"]:
            yield "ivs"
        if r["strokes"] >= 25:
            yield "complex"
        if len(r["cp"]) == 7 and "U+1B001" <= r["cp"] <= "U+1B11E":
            yield "kana"
        if r["jis"]:
            yield "jis"
            yield str(r["level"])
            if r["level"]:
                yield "kanji"
        else:
            yield "other"


def parse(r):
    for k, v in r.items():
        if not v:
            r[k] = None
        elif k in (
            "index",
            "gid",
            "strokes",
            "noto_gid",
            "level",
            "terminals",
        ) or k.endswith(("_holes", "_cc")):
            r[k] = int(v)
        elif k in ("active", "brush", "cut", "hook"):
            r[k] = v == "True"
        elif k.endswith(("_primary", "_noto", "_original", "_standard")):
            r[k] = float(v)
    return r


def read(root, limit):
    digest = hashlib.sha256()
    for n in range(limit):
        key = f"{n:03}"
        raw = (root / "chunks" / (key + ".json")).read_bytes()
        digest.update(raw)
        src = json.loads(raw)
        with (root / "scores" / (key + ".csv")).open() as f:
            rows = list(csv.DictReader(f))
        assert len(src) == len(rows)
        for i, (row, s) in enumerate(zip(rows, src)):
            r = parse(row)
            assert (r["index"], r["kage"], r["cp"], str(r["gid"])) == (
                n * 256 + i,
                s["kage"],
                s["cp"],
                s["gid"],
            )
            r["kind"] = KINDS[int(s["mk"])]
            r["groups"] = " ".join(groups(r))
            yield r
    print("chunks sha256", digest.hexdigest())


def stats(scores):
    v = np.asarray(scores)
    if not len(v):
        return None
    p10, median, p90 = np.percentile(v, [10, 50, 90])
    return {
        "n": len(v),
        "mean": float(v.mean()),
        "p10": float(p10),
        "median": float(median),
        "p90": float(p90),
        "below50": int((v < 0.5).sum()),
        "at90": int((v >= 0.9).sum()),
    }


def paired(rows, target):
    metrics = [e + "_" + target for e in ENGINES]
    valid = [r for r in rows if all(r[k] is not None for k in metrics)]
    if not valid:
        return None
    result = {"n": len(valid)}
    for engine, metric in zip(ENGINES, metrics):
        result[engine] = stats([r[metric] for r in valid])
        result[engine]["structure_mismatch"] = sum(
            any(
                r[engine + "_" + prop] != r[target + "_" + prop]
                for prop in ("cc", "holes")
            )
            for r in valid
        )
    for left, right in (
        ("standard", "original"),
        ("fitted", "standard"),
        ("fitted", "original"),
    ):
        delta = np.array(
            [r[left + "_" + target] - r[right + "_" + target] for r in valid]
        )
        result[left + "_vs_" + right] = {
            "delta": float(delta.mean()),
            "better": int((delta > 0).sum()),
            "worse": int((delta < 0).sum()),
            "down05": int((delta <= -0.05).sum()),
        }
    return result


def gap(r, engine):
    return sum(
        abs(r[engine + "_" + prop] - r["primary_" + prop]) for prop in ("cc", "holes")
    )


def summarize(rows):
    data = {
        "count": len(rows),
        "brush": sum(r["brush"] for r in rows),
        "failures": {e: sum(bool(r[e + "_error"]) for r in rows) for e in ENGINES},
        "primary": paired(rows, "primary"),
        "noto": paired(rows, "noto"),
    }
    common = [r for r in rows if all(r[e + "_noto"] is not None for e in ENGINES)]
    data["common_primary"] = paired(common, "primary")
    data["aligned"] = (
        {
            key: stats([r[key] for r in common])
            for key in common[0]
            if key.startswith("aligned_")
        }
        if common
        else None
    )
    data["ipa_noto"] = stats([r["primary_noto"] for r in common])
    data["noto_coverage"] = sum(r["primary_noto"] is not None for r in rows)
    comparable = [
        r
        for r in rows
        if r["standard_primary"] is not None and r["fitted_primary"] is not None
    ]
    risks = [r for r in comparable if gap(r, "fitted") > gap(r, "standard")]
    data["structure_worse"] = len(risks)
    data["structure_worse_at90"] = sum(r["fitted_primary"] >= 0.9 for r in risks)
    data["both_better"] = sum(
        r["fitted_primary"] > r["standard_primary"]
        and r["fitted_noto"] > r["standard_noto"]
        for r in common
    )
    data["tradeoff"] = sum(
        r["fitted_primary"] > r["standard_primary"]
        and r["fitted_noto"] < r["standard_noto"]
        for r in common
    )
    for key in [
        "legacy_original",
        "standard_original",
        *[e + "_primary" for e in ENGINES],
    ]:
        data[key] = stats([r[key] for r in rows if r[key] is not None])
    return data


def write_csv(path, header, rows):
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def main(root, limit=275):
    rows = list(read(root, limit))
    with (root / "aligned.csv").open() as f:
        aligned = csv.DictReader(f)
        keys = aligned.fieldnames[2:]
        for row in rows:
            row.update(dict.fromkeys(keys))
        for a in aligned:
            i = int(a["index"])
            if i >= len(rows):
                break
            r = rows[i]
            assert r["kage"] == a["kage"] and r[keys[0]] is None
            r.update({key: float(a[key]) for key in keys})
        for r in rows:
            assert (r[keys[0]] is not None) == all(
                r[e + "_noto"] is not None for e in ENGINES
            )
    site = root / "site"
    bygroup = {g: [] for g in LABELS}
    missing = jis_cells()
    for r in rows:
        if not r["active"]:
            continue
        if r["jis"]:
            assert missing.pop(r["cp"]) == r["jis"]
        for group in r["groups"].split():
            bygroup[group].append(r)
    if limit == 275:
        assert len(rows) == 70204 and len({r["kage"] for r in rows}) == 70204
        assert [
            len(bygroup[g])
            for g in ("ipa", "gj", "kana", "kanji", "jis", "1", "2", "3", "4")
        ] == [60783, 9420, 286, 10050, 11193, 2965, 3390, 1259, 2436]
    result = {g: summarize(v) for g, v in bygroup.items()}
    (site / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    write_csv(site / "comparison.csv", rows[0].keys(), (r.values() for r in rows))
    write_csv(
        site / "missing-jis.csv",
        ["cell", "cp", "reason"],
        (
            (v, k, "sequence" if "_" in k else "no_exact_row")
            for k, v in missing.items()
        ),
    )
    keys = [
        "cp",
        "ref",
        "kage",
        "jis",
        "strokes",
        "groups",
        "brush",
        "primary_noto",
        "aligned_primary_noto",
        "standard_original",
        "original_error",
    ]
    for e in ENGINES:
        keys.extend((e + "_primary", e + "_noto", "aligned_" + e + "_noto"))
    for e in ["primary", "standard", "fitted"]:
        keys.extend((e + "_cc", e + "_holes"))
    with (site / "data.js").open("w") as out:
        out.write(
            "const labels="
            + json.dumps(LABELS)
            + ", keys="
            + json.dumps(keys)
            + ", records=[\n"
        )
        for r in bygroup["all"]:
            vals = [r["index"]] + [
                round(r[k], 7) if isinstance(r[k], float) else r[k] for k in keys
            ]
            out.write(json.dumps(vals, separators=(",", ":")) + ",\n")
        out.write("];\n")
    (site / "comparison.html").write_text(
        Path(__file__).with_name("comparison.html").read_text()
    )
    for key, group in result.items():
        values = [group[t] for t in ("primary", "noto")]
        print(
            key,
            group["count"],
            *(
                " ".join([str(v["n"])] + [f"{v[e]['mean']:.5f}" for e in ENGINES])
                if v
                else "-"
                for v in values
            ),
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]), *map(int, sys.argv[2:]))

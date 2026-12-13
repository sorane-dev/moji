"""Extract the IPAmj hentaigana sample or summarize a fit-cursive run."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean


def extract(data, out):
    size = json.loads((data / "meta.json").read_text())["sprite"]["detail_shard_size"]
    rows = []
    with (data / "index.tsv").open() as f:
        shard = None
        for i, row in enumerate(csv.DictReader(f, delimiter="\t")):
            if row["src"] != "0" or not "U+1B001" <= row["cp"] <= "U+1B11E" or len(row["cp"]) != 7:
                continue
            n, j = divmod(i, size)
            if n != shard:
                details = json.loads((data / f"details/d{n:03d}.json").read_text())
                shard = n
            d = details[j]
            row["raw"] = d["raw_kage"]
            row["deps"] = {r["name"]: r["kage"] for r in d["direct_refs"]}
            row["deps"].update(d.get("nested_refs", {}))
            rows.append(row)
    if len({r["cp"] for r in rows}) != 286 or len(rows) != 286:
        raise ValueError("expected one IPAmj row per code point U+1B001..U+1B11E")
    out.mkdir(parents=True, exist_ok=True)
    (out / "inputs.json").write_text(json.dumps(rows))


def warnings(row):
    a, b = (row["metrics"][key] for key in ("fallback", "variable"))
    flags = []
    if b["iou"] < a["iou"]:
        flags.append("IoU低下")
    if b["distant"] > a["distant"]:
        flags.append("離れた墨の増加")
    if abs(b["holes"] - row["holes"]) > abs(a["holes"] - row["holes"]):
        flags.append("穴の数の誤差増加")
    for group, labels in [
        ("topology", {"opened_counters": "穴の開き", "new_counters": "余分な穴", "missing_marks": "点の欠落"}),
        ("connectivity", {"breaks": "切断", "joins": "誤接続"}),
    ]:
        flags.extend(label for key, label in labels.items() if b[group][key] > a[group][key])
    return flags


def report(out):
    rows = json.loads((out / "results.json").read_text())
    for r in rows:
        r["metrics"]["fallback"] = r["metrics"]["smooth" if r["use_smooth"] else "opt"]
        r["warnings"] = warnings(r)
        if bool(r["warnings"]) != r["regression"]:
            raise ValueError("inconsistent review flag for " + r["cp"])
        m = r["metrics"]["variable"]
        r["priority"] = list(r["warnings"])
        if m["iou256"] < 0.90:
            r["priority"].append("IoU 0.90未満")
        if m["holes"] != r["holes"] or any(m["topology"].values()) or any(m["connectivity"].values()):
            r["priority"].append("構造に要確認箇所")
    with (out / "priority.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["cp", "id", "tiered256", "variable256", "review"])
        for r in sorted(rows, key=lambda r: r["metrics"]["variable"]["iou256"]):
            if r["priority"]:
                writer.writerow([r["cp"], r["id"], r["metrics"]["tiered"]["iou256"],
                                 r["metrics"]["variable"]["iou256"], "、".join(r["priority"])])
    with (out / "warnings.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["cp", "id", "fallback256", "variable256", "warnings128"])
        for r in sorted(rows, key=lambda r: r["metrics"]["variable"]["iou256"]):
            if r["warnings"]:
                writer.writerow([r["cp"], r["id"], r["metrics"]["fallback"]["iou256"],
                                 r["metrics"]["variable"]["iou256"], "、".join(r["warnings"])])
    with (out / "metrics.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["cp", "id", "mode", "iou128", "iou256", "soft", "h95", "distant",
                         "hole_delta", "marks", "opened", "new", "breaks", "joins", "ends"])
        for r in rows:
            for k, m in r["metrics"].items():
                t = m["topology"]
                writer.writerow([r["cp"], r["id"], k, m["iou"], m["iou256"], m["soft"],
                                 m["h95"], m["distant"], m["holes"] - r["holes"],
                                 t["missing_marks"], t["opened_counters"], t["new_counters"],
                                 m["connectivity"]["breaks"], m["connectivity"]["joins"], m["ends"]])
    print("mode       IoU128 IoU256 soft   h95    far_px  holes  topology  breaks joins ends")
    for k in rows[0]["metrics"]:
        ms = [r["metrics"][k] for r in rows]
        print(f"{k:10}", *(f"{mean(m[a] for m in ms):.4f}" for a in ["iou", "iou256", "soft", "h95"]),
              sum(m["distant"] for m in ms), sum(m["holes"] != r["holes"] for r, m in zip(rows, ms)),
              sum(any(m["topology"].values()) for m in ms),
              *(sum(m["connectivity"][a] for m in ms) for a in ["breaks", "joins"]),
              sum(m["ends"] for m in ms))
    pairs = [("initial", "variable")] if "initial" in rows[0]["metrics"] else []
    for a, b in pairs + [("opt", "smooth"), ("opt", "fallback"), ("separate", "merged"),
                 ("fallback", "tiered"), ("segment", "variable"),
                 ("tiered", "variable"), ("fixed", "variable"), ("projected", "variable"), ("fallback", "variable")]:
        diffs = [r["metrics"][b]["iou256"] - r["metrics"][a]["iou256"] for r in rows]
        print(a, "→", b, "256px +/=/−", sum(d > 0 for d in diffs), diffs.count(0),
              sum(d < 0 for d in diffs), "min", min(diffs), "max", max(diffs))
    print("selected glyphs", sum(bool(r["angles_before"]) for r in rows))
    for key in ("angles_before", "angles_after"):
        angles = [x for r in rows for x in r[key]]
        print(key, len(angles), mean(angles) if angles else None)
    for k in ["use_smooth", "merges", "use_merged", "pruned", "regression"]:
        print(k, sum(r[k] for r in rows))
    for r in rows:
        r["images"] = json.loads((out / "previews" / (r["cp"][2:] + ".json")).read_text())
    template = Path(__file__).with_name("cursive_fit.html").read_text()
    (out / "comparison.html").write_text(template.replace("__ROWS__", json.dumps(rows).replace("<", r"\u003c")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--extract", type=Path, metavar="FIT_GAP_DATA")
    args = parser.parse_args()
    if args.extract:
        extract(args.extract, args.output)
    else:
        report(args.output)

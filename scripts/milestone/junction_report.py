"""Produce an opt-in vector sidecar and a standalone, local review page."""

import csv
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import numpy as np

METRICS = ("ipa", "noto", "s16", "s24", "s48", "gap")
REASONS = {
    "pass": "採用候補",
    "noedit": "延長できる端点なし",
    "split": "隙間が残る",
    "merge": "想定外の接続・分離",
    "remote": "接続部以外の変化",
    "white": "白地の変化",
    "island": "黒の連結成分数の差が増加",
    "score": "原字との一致度低下",
}


def decision(old, score):
    if not int(score["edits"]):
        return "noedit"
    if int(score["unjoined"]) or int(score["remaining"]):
        return "split"
    if not int(score["merges"]):
        return "merge"
    if int(score["outside_peak"]) > 32 or int(score["outside"]) > 3:
        return "remote"
    if int(score["counters_delta"]) or int(score["holes"]) > int(old["selected_holes"]):
        return "white"
    if int(score["islands"]) > int(old["selected_islands"]):
        return "island"
    if float(score["proposal_ipa"]) < float(old["selected_ipa"]):
        return "score"
    return "pass"


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def compare(rows):
    stats = {}
    for field in METRICS:
        pairs = [
            (float(r["selected_" + field]), float(r["next_" + field]))
            for r in rows
            if r["selected_" + field] != ""
        ]
        if not pairs:
            continue
        a, b = np.array(pairs).T
        stats[field] = {
            "n": len(a),
            "before": float(a.mean()),
            "after": float(b.mean()),
            "up": int((b > a).sum()),
            "down": int((b < a).sum()),
            "worst": float((b - a).min()),
            "best": float((b - a).max()),
        }
        if field == "gap":
            stats[field].update(
                before_nonzero=int((a > 0).sum()), after_nonzero=int((b > 0).sum())
            )
    return stats


def run(root, out):
    site = out / "site"
    site.mkdir(exist_ok=True)
    rows = read_csv(root / "site/comparison.csv")
    cases = json.loads((out / "cases.json").read_bytes())
    proposals = read_csv(out / "proposals.csv")
    if not len(cases) == len(proposals) == len({c["index"] for c in cases}):
        raise ValueError("missing or duplicated proposal")
    records = []
    accepted = set()
    for r in rows:
        r["decision"] = "unchanged"
        for k in METRICS:
            r["next_" + k] = r["selected_" + k]
    for c, s in zip(cases, proposals):
        i = c["index"]
        r = rows[i]
        if not (
            i == int(s["index"]) == int(r["index"])
            and r["kage"] == c["kage"]
            and r["slot"] == c["slot"]
        ):
            raise ValueError(i)
        reason = decision(r, s)
        r["decision"] = reason
        s["proposal_gap"] = int(s["islands"]) + int(s["holes"])
        if reason == "pass":
            accepted.add(r["kage"])
            for k in METRICS:
                r["next_" + k] = s["proposal_" + k]
        records.append(
            {
                "ref": r["ref"],
                "cp": r["cp"],
                "kage": r["kage"],
                "route": r["route"],
                "reason": reason,
                "hits": c["hits"],
                "spacing": c.get("spacing"),
                "spacing_status": c.get("spacing_status"),
                "old": [
                    float(r["selected_" + k]) if r["selected_" + k] else None
                    for k in METRICS
                ],
                "proposed": [
                    float(s["proposal_" + k]) if s["proposal_" + k] != "" else None
                    for k in METRICS
                ],
            }
        )
    variants = read_csv(out / "ivs.csv")
    for pair in variants:
        key = "_".join(
            "new" if pair[k] in accepted else "old" for k in ("base", "variant")
        )
        if pair[key] == "1" and pair["old_old"] == "0":
            raise ValueError(f"new IVS collapse: {pair['variant']}")
        pair["after"] = pair[key]
    eligible = [r for r in rows if r["decision"] != "unchanged"]
    passed = [r for r in eligible if r["decision"] == "pass"]
    counts = Counter(r["decision"] for r in eligible)
    summary = {
        "total": len(rows),
        "cases": len(cases),
        "decisions": counts,
        "remaining": len(eligible) - len(passed),
        "pairs": len(variants),
        "identical_ivs": sum(int(r["after"]) for r in variants),
        "initially_clear": sum(int(r["selected_gap"]) == 0 for r in passed),
        "corrections_by_route": Counter(r["route"] for r in passed),
        "all": compare(rows),
        "detected": compare(eligible),
        "corrected": compare(passed),
    }
    screened = [c for c in cases if "spacing_status" in c]
    if screened:
        added = [c for c in screened if "spacing" in c]
        if any((c["kage"] in accepted) != ("spacing" in c) for c in screened):
            raise ValueError("spacing decisions changed; rerun selection")
        summary["spacing"] = {
            "tested": len(screened),
            "decisions": Counter(c["spacing_status"] for c in screened),
            "modes": Counter(c["spacing"]["mode"] for c in added),
            "routes": Counter(c["route"] for c in added),
            "added": compare([rows[c["index"]] for c in added]),
        }
    (site / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    with (site / "comparison.csv").open("w", newline="") as f:
        keys = ["index", "ref", "cp", "kage", "route", "slot", "decision"] + [
            name + "_" + k for k in METRICS for name in ("selected", "next")
        ]
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    with (site / "review.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "ref",
                "cp",
                "decision",
                "spacing_status",
                "spacing_mode",
                *proposals[0].keys(),
            ]
        )
        for r, s in zip(records, proposals):
            w.writerow(
                [
                    r["ref"],
                    r["cp"],
                    r["reason"],
                    r["spacing_status"],
                    (r["spacing"] or {}).get("mode"),
                    *s.values(),
                ]
            )
    with (out / "accepted.jsonl").open("w") as f:
        for i, record in enumerate(records):
            if i % 128 == 0:
                meta = json.loads((out / "render" / f"{i // 128:03}.json").read_bytes())
            if record["reason"] == "pass":
                item = meta[i % 128]
                if item["kage"] != record["kage"] or item["index"] != cases[i]["index"]:
                    raise ValueError(i)
                f.write(
                    json.dumps(
                        dict(
                            **item,
                            cp=record["cp"],
                            slot=cases[i]["slot"],
                            hits=record["hits"],
                        ),
                        separators=(",", ":"),
                    )
                    + "\n"
                )
    shutil.copyfile(Path(__file__).with_name("junctions.html"), site / "index.html")
    (site / "data.js").write_text(
        "const review="
        + json.dumps(
            {"records": records, "labels": REASONS, "summary": summary},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + ";\n"
    )
    print(counts)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))

"""Run paired GJ hairline comparisons. Keep human approvals and the catalog immutable."""

import argparse
import base64
import csv
import hashlib
import json
import subprocess
from pathlib import Path
from statistics import mean, median

from gj_cursive import extract, package


def read(path):
    return json.loads(path.read_text())


def run(out, tool, font):
    """Bound the working set. Reuse only chunks with the same tool, font and inputs."""
    rows = read(out / "inputs.json")
    stamp = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (tool, font)]
    source = ["--acgjm", str(font)]
    subprocess.run(
        [tool, "audit-trim", *source, "--input", out / "inputs.json", "--out-dir", out],
        check=True,
    )
    chunks = []
    for start in range(0, len(rows), 48):
        part = rows[start : start + 48]
        folder = out / "full" / part[0]["kage"]
        chunks.append(part[0]["kage"])
        folder.mkdir(parents=True, exist_ok=True)
        inp, done = folder / "inputs.json", folder / "run.json"
        if (
            done.exists()
            and read(done) == stamp
            and read(inp) == part
            and (folder / "results.json").exists()
        ):
            continue
        done.unlink(missing_ok=True)
        inp.write_text(json.dumps(part, sort_keys=True))
        subprocess.run(
            [
                tool,
                "fit-cursive",
                *source,
                "--lock-standard",
                "--refine",
                "--trim-strays",
                "--input",
                inp,
                "--out-dir",
                folder,
            ],
            check=True,
        )
        done.write_text(json.dumps(stamp))
        print(f"{start + len(part)}/{len(rows)}", flush=True)
    (out / "chunks.json").write_text(json.dumps(chunks))
    run_selected(out, tool, font)


def run_selected(out, tool, font):
    """Use the stored paths, including their original radii and pen-up boundaries."""
    original = {r["kage"]: r for r in read(out / "inputs.json")}
    selected = {}
    for first in read(out / "chunks.json"):
        for result in read(out / "full" / first / "results.json"):
            name = result["id"]
            if name in selected:
                raise ValueError(f"duplicate selection {name}")
            selected[name], _ = package(original[name], result)
    folder = out / "selected-cut"
    folder.mkdir(exist_ok=True)
    path = folder / "selected.json"
    with path.open("w") as stream:
        json.dump([selected[k] for k in original], stream, separators=(",", ":"))
    subprocess.run(
        [
            tool,
            "audit-trim",
            "--input",
            out / "inputs.json",
            "--acgjm",
            font,
            "--selected",
            path,
            "--out-dir",
            folder,
            "--previews",
        ],
        check=True,
    )


def structure(m, holes):
    return {
        **m["topology"],
        **m["connectivity"],
        "components": abs(m["cc_diff"]),
        "holes": abs(m["holes"] - holes),
    }


def compare(before, after, holes):
    a, b = structure(before, holes), structure(after, holes)
    worse = [k for k in a if b[k] > a[k]]
    return {
        "before": before["iou256"],
        "after": after["iou256"],
        "delta": after["iou256"] - before["iou256"],
        "before128": before["iou"],
        "after128": after["iou"],
        "struct_before": sum(a.values()),
        "struct_after": sum(b.values()),
        "worse": " ".join(worse),
        "better": " ".join(k for k in a if b[k] < a[k]),
        "distant_before": before["distant"],
        "distant_after": after["distant"],
    }


def recommendation(before, after, holes, approval):
    """Only consult fit-resolution criteria. The 256px numbers are for reporting."""
    if approval is not None:
        return "approved"
    if after is None:
        return "unavailable"
    a, b = structure(before, holes), structure(after, holes)
    if any(b[k] > v for k, v in a.items()) or after["distant"] > before["distant"]:
        return "keep"
    if after["iou"] <= before["iou"] or after["soft"] < before["soft"]:
        return "keep"
    return "propose"


def review_gain(row):
    """Descriptive subset only. Never use the measured 256px gain for fit selection."""
    return (
        not row["approved"]
        and row["delta"] > 0
        and not row["worse"]
        and row["distant_after"] <= row["distant_before"]
    )


def stats(rows):
    if not rows:
        return {"n": 0}
    return {
        "n": len(rows),
        "before": mean(r["before"] for r in rows),
        "after": mean(r["after"] for r in rows),
        "delta": mean(r["delta"] for r in rows),
        "median_delta": median(r["delta"] for r in rows),
        "improved": sum(r["delta"] > 0 for r in rows),
        "unchanged": sum(r["delta"] == 0 for r in rows),
        "declined": sum(r["delta"] < 0 for r in rows),
        "down_over_1pp": sum(r["delta"] < -0.01 for r in rows),
        "struct_before": sum(r["struct_before"] > 0 for r in rows),
        "struct_after": sum(r["struct_after"] > 0 for r in rows),
        "struct_worse": sum(bool(r["worse"]) for r in rows),
        "breaks_worse": sum("breaks" in r["worse"] for r in rows),
        "joins_worse": sum("joins" in r["worse"] for r in rows),
        "distant_worse": sum(r["distant_after"] > r["distant_before"] for r in rows),
        "distant_pixels_before": sum(r["distant_before"] for r in rows),
        "distant_pixels_after": sum(r["distant_after"] for r in rows),
        "above95_before": sum(r["before"] >= 0.95 for r in rows),
        "above95_after": sum(r["after"] >= 0.95 for r in rows),
        "above98_before": sum(r["before"] >= 0.98 for r in rows),
        "above98_after": sum(r["after"] >= 0.98 for r in rows),
        "higher_score_worse_structure": sum(
            bool(r["worse"]) and r["delta"] > 0 for r in rows
        ),
    }


def summary(rows):
    return {
        name: stats([r for r in rows if include(r)])
        for name, include in [
            ("all", lambda r: True),
            ("cursive", lambda r: r["group"] != "other"),
            ("recorded", lambda r: r["group"] == "recorded"),
            (
                "cursive_unreviewed",
                lambda r: r["group"] != "other" and not r["approved"],
            ),
            ("other", lambda r: r["group"] == "other"),
            ("moji", lambda r: r["mk"] in ("0", "1")),
            ("existing", lambda r: r["mk"] == "4"),
            ("available", lambda r: r["available"]),
        ]
    }


def write_csv(path, records):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=records[0].keys())
        w.writeheader()
        w.writerows(records)


def render_images(output, source, result, mode):
    images = read(source / "previews" / (result["cp"][2:] + ".json"))
    cut = read(
        output.parent / "selected-cut" / "previews" / (result["cp"][2:] + ".json")
    )
    if cut["before"] != images[mode] or cut["reference"] != images["reference"]:
        raise ValueError(f"rendered image mismatch {result['id']}")
    images["cut"] = cut["cut"]
    for kind, key in [
        ("ref", "reference"),
        ("before", mode),
        ("cut", "cut"),
        ("after", "trim" if "trim" in result["metrics"] else mode),
    ]:
        data = images[key].removeprefix("data:image/png;base64,")
        (output / (result["id"] + "-" + kind + ".png")).write_bytes(
            base64.b64decode(data, validate=True)
        )


def report(out, approved=None):
    inputs = read(out / "inputs.json")
    keys = [x["kage"] for x in inputs]
    if keys != [f"jgj-{n:06d}" for n in range(1, 9421)]:
        raise ValueError("expected GJ000001 through GJ009420 in order")
    original = {r["kage"]: r for r in inputs}
    approvals = (
        {
            r["glyph"]: r["candidate"]
            for r in read(approved)["items"]
            if r["status"] == "approved"
        }
        if approved
        else {}
    )
    with (out / "audit.jsonl").open() as f:
        cut = [json.loads(line) for line in f]
    if [r["id"] for r in cut] != keys:
        raise ValueError("missing or out-of-order cut-only record")
    simple = []
    for r in cut:
        item = original[r["id"]]
        simple.append(
            dict(
                id=r["id"],
                group=item["group"],
                mk=item["mk"],
                approved=r["id"] in approvals,
                available=bool(r["paths"]),
                **compare(r["before"], r["cut"], r["holes"]),
            )
        )
    write_csv(out / "cut-only.csv", simple)
    with (out / "selected-cut" / "audit.jsonl").open() as f:
        selected = [json.loads(line) for line in f]
    if [r["id"] for r in selected] != keys:
        raise ValueError("missing or out-of-order selected record")
    direct = {}
    all_rows = {}
    cautious = []
    same_base = []
    assets = out / "images"
    assets.mkdir(exist_ok=True)
    for first in read(out / "chunks.json"):
        if first not in original:
            raise ValueError(f"unknown chunk {first}")
        folder = out / "full" / first
        expected = read(folder / "inputs.json")
        results = read(folder / "results.json")
        if len(expected) != len(results):
            raise ValueError(f"incomplete results in {folder}")
        for i, r in enumerate(results):
            name = r["id"]
            item = original[name]
            if name in all_rows or item != expected[i]:
                raise ValueError(f"stale or duplicate input {name}")
            baseline, _ = package(item, r)
            mode = baseline["selection"]["mode"]
            metrics = r["metrics"]
            if (
                metrics["source"]["iou256"]
                != cut[int(name[4:]) - 1]["source"]["iou256"]
            ):
                raise ValueError(f"source render mismatch {name}")
            available = "trim" in metrics
            if available != bool(r.get("trim_brush", {}).get("paths")):
                raise ValueError(f"brush mismatch {name}")
            if name in approvals:
                target = approvals[name]
                brush = (
                    r.get("trim_brush")
                    if target["selection"]["mode"] == "trim"
                    else baseline.get("brush")
                )
                if target["standard"] != r["standard"] or target["brush"] != brush:
                    raise ValueError(f"approval does not match {name}")
            before = metrics[mode]
            after = metrics.get("trim", before)
            choice = recommendation(
                before, metrics.get("trim"), r["holes"], approvals.get(name)
            )
            initial = before
            if name in approvals and approvals[name]["selection"]["mode"] == "trim":
                initial = after
            proposed = after if choice == "propose" else initial
            common = {
                "id": name,
                "group": item["group"],
                "mk": item["mk"],
                "approved": name in approvals,
                "available": available,
            }
            ctrl = selected[int(name[4:]) - 1]
            if ctrl["holes"] != r["holes"] or any(
                before[k] != v for k, v in ctrl["before"].items()
            ):
                raise ValueError(f"selected baseline mismatch {name}")
            direct[name] = {
                **common,
                "available": mode != "source",
                "mode": mode,
                **compare(before, ctrl["cut"], r["holes"]),
            }
            cautious.append({**common, **compare(initial, proposed, r["holes"])})
            base_mode = mode if mode in ("fill", "trace") else "fine"
            base = metrics[base_mode]
            same_base.append(
                {**common, **compare(base, metrics.get("trim", base), r["holes"])}
            )
            row = {
                **common,
                "base_mode": base_mode,
                "base": base["iou256"],
                "recommendation": choice,
                "guarded": proposed["iou256"],
                "cut": direct[name]["after"],
                "cut_worse": direct[name]["worse"],
                "mode": mode,
                "source": metrics["source"]["iou256"],
                **compare(before, after, r["holes"]),
            }
            row["review_gain"] = review_gain(row)
            all_rows[name] = row
            render_images(assets, folder, r, mode)
    if set(all_rows) != set(keys):
        raise ValueError(f"only {len(all_rows)} of {len(keys)} results")
    rows = [all_rows[k] for k in keys]
    write_csv(out / "comparison.csv", rows)
    direct_rows = [direct[k] for k in keys]
    write_csv(out / "selected-cut.csv", direct_rows)
    data = {
        "selected_cut": summary(direct_rows),
        "cut_only": summary(simple),
        "refit": summary(rows),
        "same_base": summary(same_base),
        "guarded": summary(cautious),
        "source_iou256": mean(r["source"] for r in rows),
        "review_gain": sum(r["review_gain"] for r in rows),
        "recommended": sum(r["recommendation"] == "propose" for r in rows),
    }
    (out / "summary.json").write_text(json.dumps(data, indent=2))
    html = Path(__file__).with_suffix(".html").read_text()
    (out / "comparison.html").write_text(
        html.replace(
            "/*ROWS*/", json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c")
        )
    )
    print(json.dumps(data["refit"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--extract", type=Path)
    parser.add_argument("--run", type=Path, metavar="CLI")
    parser.add_argument("--acgjm", type=Path)
    parser.add_argument("--approved", type=Path)
    args = parser.parse_args()
    if args.extract:
        extract(args.extract, args.out, all_gj=True)
    if args.run:
        if not args.acgjm:
            parser.error("--run requires --acgjm")
        run(args.out, args.run, args.acgjm)
    if not args.extract or args.run:
        report(args.out, args.approved)

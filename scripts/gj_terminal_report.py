# /// script
# requires-python = ">=3.9"
# dependencies = ["numpy", "pillow"]
# ///
"""Compare Mincho terminal proposals with the exact saved GJ and hook baselines."""

import argparse
import base64
import csv
import io
import json
from itertools import zip_longest
from pathlib import Path

import numpy as np
from gj_trim_audit import compare, stats, write_csv
from PIL import Image


def read_rows(path):
    with path.open() as stream:
        for line in stream:
            yield json.loads(line)


def endpoint_errors(changes, masks, row):
    """Count mismatched pixels in matching 32px squares at pre-fit endpoints."""
    ref = masks["ref"]
    for key in ("before", "after"):
        ink = masks[key]
        if (ink & ref).sum() / (ink | ref).sum() != row[key]:
            raise ValueError(f"image and IoU disagree for {row['id']}")
    for c in changes:
        x, y = (round(c[k] * 256 / 200) for k in ("x", "y"))
        area = np.s_[max(0, y - 16) : y + 16, max(0, x - 16) : x + 16]
        for k in ("before", "after"):
            c[k] = int(np.count_nonzero(masks[k][area] != ref[area]))


def prepare_trim(original, out):
    """Reuse the full trim run without fitting the centerlines again."""
    items = {r["kage"]: r for r in json.loads((original / "inputs.json").read_text())}
    picks = {}
    for key in json.loads((original / "chunks.json").read_text()):
        for r in json.loads((original / "full" / key / "results.json").read_text()):
            name = r["id"]
            src = items[name]
            if (
                name in picks
                or src["cp"] != r["cp"]
                or int(src["gid"]) != r["gid"]
                or r["standard"] != {"raw": src["raw"], "deps": src["deps"]}
            ):
                raise ValueError(f"invalid trim input {name}")
            picks[name] = {
                "kage": name,
                "cp": src["cp"],
                "gid": src["gid"],
                "standard": r["standard"],
                "selection": {"mode": "trim"},
                "brush": r["trim_brush"],
            }
    out.mkdir(exist_ok=True, parents=True)
    with (out / "selected.json").open("w") as stream:
        json.dump([picks[k] for k in items], stream, separators=(",", ":"))


def report(original, out, hooks):
    if hooks:
        prior = list(read_rows(hooks / "audit.jsonl"))
    else:
        with (original / "comparison.csv").open() as stream:
            prior = list(csv.DictReader(stream))
    if [r["id"] for r in prior] != [f"jgj-{n:06d}" for n in range(1, 9421)]:
        raise ValueError("incomplete terminal baseline")
    hook_effect = []
    rows, gallery, endpoints = [], [], []
    assets = out / "images"
    assets.mkdir(exist_ok=True)
    for old, r in zip_longest(prior, read_rows(out / "audit.jsonl")):
        if old is None or r is None:
            raise ValueError("terminal result count mismatch")
        name = r["id"]
        if hooks and any(
            old.get(key) != r.get(key)
            for key in ("id", "cp", "holes", "before", "hook", "hook_brush")
        ):
            raise ValueError(f"stale hook baseline {name}")
        if not hooks and (
            old["id"] != name or float(old["after"]) != r["before"]["iou256"]
        ):
            raise ValueError(f"stale trim baseline {name}")
        before = r.get("hook", r["before"])
        hook_effect.append(compare(r["before"], before, r["holes"]))
        after = r.get("terminal", before)
        changes = r.get("changes", [])
        kinds = [c["kind"] for c in changes]
        row = dict(
            id=name,
            serif=kinds.count("serif"),
            foot=kinds.count("foot"),
            **compare(before, after, r["holes"]),
        )
        row["local_worse"] = 0
        rows.append(row)
        if not changes:
            continue
        preview = json.loads((out / "previews" / (r["cp"][2:] + ".json")).read_text())
        masks = {}
        for key, label in [
            ("reference", "ref"),
            ("hook" if "hook" in r else "before", "before"),
            ("terminal", "after"),
        ]:
            data = base64.b64decode(
                preview[key].removeprefix("data:image/png;base64,"), validate=True
            )
            verify = label == "ref" or (label == "before" and "hook" not in r)
            baseline = "after" if label == "before" and not hooks else label
            if (
                verify
                and data
                != (original / "images" / f"{name}-{baseline}.png").read_bytes()
            ):
                raise ValueError(f"stale preview {name}")
            with Image.open(io.BytesIO(data)) as img:
                masks[label] = np.asarray(img.getchannel("A")) >= 128
            (assets / f"{name}-{label}.png").write_bytes(data)
        endpoint_errors(changes, masks, row)
        row["local_worse"] = sum(c["after"] > c["before"] for c in changes)
        endpoints.extend({"id": name, **c} for c in changes)
        gallery.append(
            {
                "id": name[4:],
                "before": row["before"],
                "after": row["after"],
                "changes": changes,
            }
        )
    write_csv(out / "comparison.csv", rows)
    if endpoints:
        write_csv(out / "endpoints.csv", endpoints)
    proposed = [r for r in rows if r["serif"] or r["foot"]]
    result = {
        "hook_stage": stats(hook_effect),
        "all": stats(rows),
        "local_worse": sum(r["local_worse"] > 0 for r in rows),
        "global_gain_local_loss": sum(
            r["local_worse"] > 0 and r["delta"] > 0 for r in rows
        ),
        "proposed": stats(proposed),
        "serif_only": stats([r for r in proposed if not r["foot"]]),
        "foot_only": stats([r for r in proposed if not r["serif"]]),
        "both": stats([r for r in proposed if r["serif"] and r["foot"]]),
        "endings": {k: sum(r[k] for r in rows) for k in ("serif", "foot")},
    }
    for kind in ("serif", "foot"):
        region = [v for v in endpoints if v["kind"] == kind]
        result[kind + "_pixels"] = {
            "before": sum(v["before"] for v in region),
            "after": sum(v["after"] for v in region),
            "better": sum(v["after"] < v["before"] for v in region),
            "worse": sum(v["after"] > v["before"] for v in region),
        }
    (out / "summary.json").write_text(json.dumps(result, indent=2))
    template = Path(__file__).with_suffix(".html").read_text()
    template = template.replace(
        "BASELINE", "従来の自動選択" if hooks else "髭除去・再調整後の筆跡"
    )
    (out / "comparison.html").write_text(
        template.replace(
            "/*DATA*/",
            json.dumps(gallery, separators=(",", ":")).replace("<", "\\u003c"),
        )
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("out", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--hooks", type=Path)
    group.add_argument("--trim", action="store_true")
    group.add_argument("--prepare-trim", action="store_true")
    args = parser.parse_args()
    if args.prepare_trim:
        prepare_trim(args.original, args.out)
    else:
        report(args.original, args.out, args.hooks)

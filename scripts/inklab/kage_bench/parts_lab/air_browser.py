"""Compare the compiled offline reader worker against the Rust trials.

Pass the same print and exclusion to the browser. Start from the browser's
own first pair. Exercise the worker's existing byte interface without
overriding a model, outcome or layout. Keep the exceptional rows by code
so that a mismatch cannot be hidden by equal aggregate counts.
"""

import itertools
import json
from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path

from playwright.sync_api import sync_playwright
from sources import ROOT, hash_of

from . import HOME
from .transfer import check

MEASURE = """
({pixels,code})=>{
  const row={code};
  try{
    const hit=call(1,from64(pixels),0,code);
    const first=hit.trials[0];
    row.first=first.kage;
    row.inspection=hit.inspection;
    const frame=encode.encode(JSON.stringify({parts:first.draft.parts,weight:0}));
    const result=call(9,frame);
    row.last=result.kage;
    row.score=result.contact;
    row.cost=result.strength;
  }catch(e){row.error=String(e);}
  return row;
}
"""


def each(directory, group, expected, before):
    data = directory.parent / "reader" / group
    target = directory / group
    with (
        (data / "ink.bin").open("rb") as ink,
        (data / "omit").open() as codes,
        (target / (before + ".jsonl")).open() as first,
        (target / (expected + ".jsonl")).open() as adaptive,
    ):
        for code, a, b in zip(
            map(int, codes),
            map(json.loads, first),
            map(json.loads, adaptive),
            strict=True,
        ):
            mask = ink.read(128 * 128)
            check(
                a["omit"] == b["omit"] == code and len(mask) == 128 * 128,
                "misaligned print",
            )
            yield {"pixels": b64encode(mask).decode("ascii"), "code": code}, a, b
        check(not ink.read(1), "extra pixels")


def compare(root, page, group, end, expected_name, before):
    # Read each print once in the packaged worker on the same path as
    # the interactive editor. Keep this operation independent of Rust's
    # outcome, including the absence of a result.
    directory = root.parent / "reader" / group
    with (directory / "ink.bin").open("rb") as masks:
        codes = list(map(int, (directory / "omit").read_text().split()))
        (worker,) = page.workers
        outputs = []
        for i, code in enumerate(codes):
            if end and i >= end:
                break
            mask = masks.read(128 * 128)
            check(len(mask) == 128 * 128, "short mask")
            outputs.append(
                worker.evaluate(
                    MEASURE, {"code": code, "pixels": b64encode(mask).decode("ascii")}
                )
            )
            if i % 100 == 0:
                print(group, i, flush=True)
    ok = bad = 0
    diff = []
    largest = 0.0
    inspection_error = 0.0
    flagged = 0

    source = (
        itertools.islice(each(root, group, expected_name, before), end)
        if end
        else each(root, group, expected_name, before)
    )
    for (params, a, b), result in zip(source, outputs, strict=True):
        check(result["code"] == params["code"], "different root")
        errors = []
        for name, expected in [("first", a), ("last", b)]:
            if expected.get("trials"):
                if result.get(name) != expected["trials"][0]["kage"]:
                    errors.append(name)
            elif name in result:
                errors.append(name + " unexpected")
        if before in ("inspection", "stable"):
            ref = a.get("inspection")
            actual = result.get("inspection")
            if bool(ref) != bool(actual) or (a.get("trials") and not ref):
                errors.append("missing or spurious inspection")
            elif ref:
                if ref["check"] != actual["check"]:
                    errors.append("different inspection advice")
                flagged += int(any(ref["check"]))
                delta = max(
                    abs(a - b)
                    for a, b in zip(ref["priority"], actual["priority"], strict=True)
                )
                inspection_error = max(delta, inspection_error)
                if not delta < 1e-8:
                    errors.append("different inspection score")
        if b.get("contact") is not None:
            ok += 1
            score = result.get("score")
            if score is None:
                errors.append("no score")
            else:
                d = abs(score - b["contact"])
                largest = max(largest, d)
                if d > 1e-8:
                    errors.append("different score")
                if result["cost"] != (0.125 if b["contact"] >= 0.5 else 1.0):
                    errors.append("different branch")
        else:
            bad += 1
            if result.get("score") is not None:
                errors.append("unexpected score")
        if errors:
            row = {"code": params["code"], "differences": errors}
            diff.append(row)
            if len(diff) <= 8:
                print(row, str(result.get("error", ""))[:80], flush=True)
    return {
        "available": ok,
        "absent": bad,
        "different": diff,
        "maxScoreDifference": largest,
        "input": hash_of(root.parent / "reader" / group / "ink.bin"),
        "codes": hash_of(root.parent / "reader" / group / "omit"),
        "before": hash_of(root / group / (before + ".jsonl")),
        "first": before,
        "flagged": flagged,
        "maxInspectionError": inspection_error,
        "expected": hash_of(root / group / (expected_name + ".jsonl")),
        "variant": expected_name,
    }


def replay(html, out, group, end, expected, before):
    check(not out.exists(), "choose a fresh file")
    with sync_playwright() as playwright:
        app = playwright.chromium.launch(
            executable_path="/usr/bin/google-chrome", args=["--disable-gpu"]
        )
        ctx = app.new_context(offline=True)
        p = ctx.new_page()
        p.goto(html.resolve().as_uri())
        p.locator("#draft[data-revision]").wait_for(timeout=60000)
        p.locator("body:not(.wait)").wait_for(state="attached", timeout=60000)
        check(p.locator("#error").is_hidden(), "initialization")
        report = compare(HOME.parent / "forms", p, group, end, expected, before)
        report.update(
            {"set": group, "html": hash_of(html), "browser": app.version, "limit": end}
        )
        ctx.close()
        app.close()
    out.write_text(json.dumps(report, indent=1, allow_nan=False) + "\n")
    print(
        group,
        report["available"],
        report["absent"],
        len(report["different"]),
        report["maxScoreDifference"],
        report["maxInspectionError"],
        flush=True,
    )
    check(not report["different"], "worker differs from native run")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("group", choices=("test", "extra"))
    p.add_argument("out", type=Path)
    p.add_argument("--html", type=Path, default=ROOT / "read.html")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--expected", choices=("adaptive", "margin"), default="adaptive")
    p.add_argument(
        "--before", choices=("batch", "inspection", "stable"), default="stable"
    )
    a = p.parse_args()
    replay(a.html, a.out, a.group, a.limit, a.expected, a.before)

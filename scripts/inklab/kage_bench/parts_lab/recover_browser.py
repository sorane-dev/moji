"""Compare all editable pairs in the packaged web worker with the CLI.

The editor keeps the chosen direction while comparing candidates. Record
the number of pairs crossing that boundary rather than crediting them.
Check the root from a second proof call, not just returned names.
"""

import argparse
import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
from sources import hash_of

from . import HOME
from .site import WEB
from .transfer import check

READ = """({pixels, code})=>{
 const v=call(12,from64(pixels),0,code);
 const q=v.trials[0];
 const data=encode.encode(JSON.stringify({parts:q.draft.parts,weight:0}));
 const z=call(2,data);
 return {root:z.root,axis:v.axis,pairs:v.trials.map((u,j)=>[u.kage,v.recovery[j].support,v.recovery[j].entries])}
}"""


def validate(html, group, start, stop, variants=False):
    f = HOME.parent / "forms"
    source = HOME.parent / "reader" / group
    data = f / group / "recovered.jsonl"
    lib = f.parent / "regional" if variants else f
    codes = list(map(int, (source / "omit").read_text().split()))
    n = len(codes)
    if stop is None:
        stop = n
    check(0 <= start < stop <= n, "invalid range")
    report = {
        "set": group,
        "source": hash_of(data),
        "start": start,
        "stop": stop,
        "size": n,
        "wasm": hash_of(lib / ("reader.wasm" if variants else "pool.wasm")),
        "dictionary": hash_of(lib / "parts.gz"),
        "worker": hash_of(WEB / "worker.js"),
    }
    packaged = html.read_text()
    check(
        (WEB / "worker.js").read_text().strip()
        in json.loads(packaged.split("let local = ", 1)[1].split(";\n", 1)[0])["worker"]
        and report["wasm"] in packaged
        and report["dictionary"] in packaged,
        "wrong worker",
    )
    del packaged
    count = skipped = 0
    largest = 0.0
    mismatches = []
    with (
        sync_playwright() as pw,
        (source / "ink.bin").open("rb") as raw,
        data.open() as trials,
    ):
        app = pw.chromium.launch(
            executable_path="/usr/bin/google-chrome", args=["--disable-gpu"]
        )
        report["browser"] = app.version
        p = app.new_page(offline=True)
        p.goto(html.resolve().as_uri())
        p.wait_for_selector("#draft[data-revision]", timeout=60000)
        p.wait_for_selector("body:not(.wait)", state="attached", timeout=60000)
        (worker,) = p.workers
        for i, (code, line) in enumerate(zip(codes, trials, strict=True)):
            if i < start or i >= stop:
                continue
            raw.seek(i * 128 * 128)
            sample = raw.read(128 * 128)
            check(len(sample) == 128 * 128, "incomplete mask")
            result = worker.evaluate(
                READ, {"pixels": base64.b64encode(sample).decode("ascii"), "code": code}
            )
            row = json.loads(line)
            check(row["omit"] == code, "wrong order")
            original = row["pairs"][:3]
            axis = original[0]["axis"]
            expected = [v for v in original if v.get("trial") and v["axis"] == axis]
            skipped += len(original) - len(expected)
            if (
                len(expected) != len(result["pairs"])
                or axis != result["axis"]
                or expected[0]["trial"]["kage"] != result["root"]
            ):
                mismatches.append([i, code, "source"])
            for j, (v, (kage, support, entries)) in enumerate(
                zip(expected, result["pairs"], strict=False)
            ):
                err = abs(support - v["support"])
                largest = max(largest, err)
                if kage != v["trial"]["kage"] or entries != v["entries"] or err > 1e-8:
                    mismatches.append([i, code, j, err])
                count += 1
            if (i - start) % 100 == 0:
                print(group, i, flush=True)
        app.close()
    report.update(
        {
            "displayed": count,
            "otherAxis": skipped,
            "mismatches": mismatches,
            "maxError": largest,
        }
    )
    return report


def collect(paths):
    blocks = sorted(
        (json.loads(path.read_bytes()) for path in paths), key=lambda s: s["start"]
    )
    meta = ("set", "source", "size", "wasm", "worker", "browser", "dictionary")
    reference = {k: blocks[0][k] for k in meta}
    start = 0
    for part in blocks:
        check(
            part["start"] == start and all(reference[k] == part[k] for k in meta),
            "missing or wrong shard",
        )
        start = part["stop"]
    check(start == reference["size"], "incomplete coverage")
    return {
        **reference,
        "displayed": sum(p["displayed"] for p in blocks),
        "otherAxis": sum(p["otherAxis"] for p in blocks),
        "mismatches": [v for p in blocks for v in p["mismatches"]],
        "maxError": max(p["maxError"] for p in blocks),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("html", type=Path)
    p.add_argument("set", choices=("val", "test", "extra"))
    p.add_argument("output", type=Path)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--end", type=int)
    p.add_argument("--variants", action="store_true")
    p.add_argument("--collect", type=Path, nargs="+")
    a = p.parse_args()
    summary = (
        collect(a.collect)
        if a.collect
        else validate(a.html, a.set, a.start, a.end, a.variants)
    )
    check(summary["set"] == a.set, "wrong suite")
    a.output.write_text(json.dumps(summary, indent=1, allow_nan=False) + "\n")
    print(summary["displayed"], len(summary["mismatches"]), summary["maxError"])
    check(not summary["mismatches"], "different worker result")

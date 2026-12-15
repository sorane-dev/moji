"""Verify every gallery record against the measured editor strokes."""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import which
import numpy as np
from playwright.sync_api import sync_playwright

from sources import ROOT, hash_of
from tip_editor_score import samples
from tip_web import OUT


INSPECT = """async ()=>{
    const results=[], {records}=await portfolio();
    for(const r of records){
      const group=await actualCuts(r);
      const {items,slot}=group;
      const body=cardSet(group,true);
      if((body.match(/<svg/g)||[]).length!==8)throw Error("missing diagram");
      for(const item of items){
        const p=item.parts[item.layer].main;
        const q=item.end;
        if(!q.every(Number.isFinite)||q[0]!==p.at(-2)||q[1]!==p.at(-1)||q.at(-2)!==p[0]||q.at(-1)!==p[1])throw Error("open contour");
      }
      results.push({id:r.id,paths:items.map(t=>t.end),slot,scores:r.scores});
    }
    return results;
}"""


def gallery(o, rows):
    base = o.root / "nibs"
    prev = np.load(base / "transfer" / "old.npz")
    new = np.load(base / "transfer" / "new.npz")
    info = json.loads((base / "transfer" / "edition.json").read_text())
    with np.load(base / "cast.npz") as b:
        f = b["feat"]
    peak = 0.0
    assert len(rows) == 72
    for record, sample in zip(info["examples"], rows, strict=True):
        i = record["id"]
        assert sample["id"] == i
        _, cp, _, k, j, _ = new["tags"][i]
        assert ord(record["c"]) == cp and k == record["role"]
        assert np.allclose(
            sample["scores"],
            [prev["originalRounded"][i], prev["editorRounded"][i], new["editorRounded"][i]],
            atol=1e-5,
        )
        for ref, path in zip([prev, new], sample["paths"][1:3], strict=True):
            computed = samples(path, f[j, :2], k)
            peak = max(peak, float(np.abs(computed - ref["arcs"][i]).max()))
    assert peak < 0.001, peak
    print("all 72 on both pens, maximum rounding", peak)
    return dict(
        n=len(rows),
        peak=peak,
        page=hash_of(o.page),
        examples=hash_of(base / "transfer" / "examples.json"),
    )


def run(o):
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            page = browser.new_page(viewport=dict(width=1240, height=990), device_scale_factor=1.5)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(o.page.resolve().as_uri() + "#examples")
            page.wait_for_selector(".sampleArt", timeout=15000)
            if o.view:
                page.locator("#examples").screenshot(path=o.view)
            result = gallery(o, page.evaluate(INSPECT))
            assert not errors, errors
        finally:
            browser.close()
    if o.out:
        o.out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--view", type=Path)
    p.add_argument("--out", type=Path)
    run(p.parse_args())

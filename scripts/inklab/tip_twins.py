"""Replay each reviewed pair. Separately score the visible cubic curves.

A positive assignment is not a positive reader judgment. Scores here are
not used to train or calibrate the generator. The 91 examples are not
independent measurements of 91 human preferences.
"""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
from collections import Counter
import json
import numpy as np
from playwright.sync_api import sync_playwright

from sources import ROOT, hash_of
from tip_matrix import Matrix, scaffold, BAND
from tip_editor_score import samples
from tip_binding import agreement
from tip_swap import reviewed, outcome, assigned_transfer
from tip_web import OUT

JS = """async other=>{
  const {records}=await twoLetters();
  const rows=[];
  for(let k=0;k<records.length;k++){
    const {id}=records[k];
    const {drafts,original,generated,source,pair,votes}=await twinSet(k,other);
    const blocks=[];
    for(const items of [original,generated,source]){
      const ext=items.map((t,j)=>twinExtent(t.end,pair[j].kind));
      const ink=items.map(t=>t.end);
      const d=items.map(t=>Math.hypot(t.end[0]-t.end.at(-2),t.end[1]-t.end.at(-1)));
      for(const [i,s] of items.entries()){
        const v=shiftedEnd(s,items[1-i]);
        const p=s.parts[s.layer].main;
        if(!v.every(Number.isFinite)||v[0]!==p.at(-2)||v[1]!==p.at(-1)||
           v.at(-2)!==p[0]||v.at(-1)!==p[1])throw Error("swap opened a contour");
      }
      blocks.push({ink,ext,gap:Math.abs(d[0]-d[1])});
    }
    rows.push({id,votes,blocks,codes:drafts.map(t=>t.code),ok:drafts.every(t=>t.ok)});
  }
  return rows;
}"""


def load_demo(o):
    with sync_playwright() as browser:
        b = browser.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            q = b.new_page(viewport=dict(width=1240, height=910), device_scale_factor=1.4)
            q.goto(o.page.resolve().as_uri() + "#exchange")
            q.wait_for_selector(".twinCard")
            out = q.evaluate(JS, False)
            if out[0]["votes"].get("transfer") is not None:
                second = q.evaluate(JS, True)
            else:
                second = None
            if o.view:
                q.locator("#twinBoard").screenshot(path=o.view)
            return out, second
        finally:
            b.close()


def arm(values, goal):
    u = values[:, 0] - values[:, 1]
    v = goal[:, 0] - goal[:, 1]
    score = (u * v).sum(-1) / 97
    score[np.linalg.norm(u, axis=1) < 0.05 * np.sqrt(97)] = 0
    return score


def analyze(root, raw, transfer=False):
    h, loc, stamps, f, a, b, votes, sel = reviewed(root)
    assert (sel == [r["id"] for r in raw]).all() and all(r["ok"] for r in raw)
    m = Matrix(root)
    idx = np.column_stack([a[sel], b[sel]])
    g = h["features"][idx]
    q = f[loc[idx]]
    goal = h["y"][idx] * m.scale**0.76 * BAND
    kinds = h["tags"][idx, 4]
    chars = h["tags"][idx, 2]
    code = np.array([r["codes"] for r in raw])
    pred = arm(code * m.scale**0.76 * BAND, goal)
    original = assigned_transfer(root, h, loc, a, b)[sel] if transfer else votes["echo-long"][sel]
    output = Counter()
    details = []
    for j, key in enumerate(["kage", "generated", "printed"]):
        arc = np.empty((len(idx), 2, 97, 2))
        other = np.empty_like(arc)
        feat = g if j == 2 else q
        for n, r in enumerate(raw):
            block = r["blocks"][j]
            assert block["gap"] < 0.13, block["gap"]
            for k, end in enumerate(block["ink"]):
                arc[n, k], other[n, k] = samples(end, feat[n, k, :2], kinds[n, k])
        for name, p in [(key, arc), (key + "Integer", other)]:
            base = scaffold(feat[..., 3], feat[..., 2])
            vector = (p - base).reshape(*idx.shape, 194) @ m.basis.T
            values = arm(vector, goal)
            output[name] = values
        if j == 2:
            assert np.all(output[key] > 0)
    for n, r in enumerate(raw):
        details.append(
            dict(
                number=n + 1,
                glyphs="".join(map(chr, chars[n])),
                role=int(kinds[n, 0]),
                family=int(h["tags"][idx[n, 0], 0]),
                pairIndex=r["id"],
                kageWidth=round(float(q[n, 0, 3]), 4),
                masterWidth=round(float(g[n, 0, 3]), 4),
                decision=outcome(original[n]),
                printedCurve=outcome(output["generated"][n]),
                measurements=[[round(z, 3) for z in b["ext"]] for b in r["blocks"]],
            )
        )
    evidence = dict(original=original, browserPoints=pred, **output)
    scores = {key: agreement(score) for key, score in evidence.items()}
    diff = {
        name: int((np.sign(x) != np.sign(original)).sum())
        for name, x in evidence.items()
        if name in ["browserPoints", "generated", "generatedInteger"]
    }
    spread = {}
    m = np.array([r["measurements"] for r in details])
    for role in [0, 3]:
        d = np.diff(m[kinds[:, 0] == role], axis=2)[:, :, 0]
        spread[str(role)] = dict(
            n=len(d),
            meanAbs=np.abs(d).mean(0).round(4).tolist(),
            medianAbs=np.median(np.abs(d), 0).round(4).tolist(),
            meanAbsError=np.abs(d[:, :2] - d[:, 2:3]).mean(0).round(4).tolist(),
            tooClose=(abs(d) < 1).sum(0).tolist(),
        )
    print("score", scores)
    print("changed", diff)
    print("measures", spread)
    return dict(cases=details, rulings=scores, changed=diff, spread=spread)


def run(o):
    folder = o.root / "nibs" / "exchange"
    doc = json.loads((folder / "held-results.json").read_text())
    records = {
        mode: json.loads((folder / (mode + "-results.json")).read_text())
        for mode in ["dev", "valid"]
    }
    rows, second = load_demo(o)
    proof = analyze(o.root, rows)
    # Two-pass publication. Only render-time labels go back into the example deck.
    # The second pass must reproduce those labels on the same pairs.
    path = folder / "swap.json"
    original = json.loads(path.read_text())
    cases = proof["cases"]
    for row, case, record in zip(rows, cases, original["records"], strict=True):
        assert row["id"] == case["pairIndex"] == record["id"]
        assert row["votes"]["echo-long"] == case["decision"] == record["votes"]["echo-long"]
        value = case["printedCurve"]
        if o.annotate:
            record["votes"]["curve"] = value
        else:
            assert row["votes"]["curve"] == value == record["votes"]["curve"]
    if second:
        extra = analyze(o.root, second, True)
        for row, case, rec in zip(second, extra["cases"], original["records"], strict=True):
            assert row["id"] == case["pairIndex"] == rec["id"]
            assert row["votes"]["transfer"] == case["decision"] == rec["votes"]["transfer"]
            if o.annotate:
                rec["votes"]["afterTransfer"] = case["printedCurve"]
            else:
                assert (
                    row["votes"]["afterTransfer"]
                    == case["printedCurve"]
                    == rec["votes"]["afterTransfer"]
                )
        doc["transferPreview"] = extra
    if o.annotate:
        path.write_text(
            json.dumps(original, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        )
        print("Recorded curve decisions. Rebuild the page and run again without --annotate.")
        return
    doc.update(
        page=hash_of(o.page),
        swap=hash_of(folder / "swap.json"),
        preview=proof,
        columns=["KAGE", "generated", "professional"],
        measure="rise over the upper shoulder or reach left of the left shoulder, per 1000 em units",
        development=records,
    )
    o.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-exchange.json"))
    p.add_argument(
        "--annotate", action="store_true", help="attach post-render decisions to the example deck"
    )
    p.add_argument("--view", type=Path, default=None)
    run(p.parse_args())

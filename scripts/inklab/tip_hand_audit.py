"""Read public font files through the same WASM and JS as the production page.

Compare the selected stroke ids, arc samples, and reference descriptors
to the pipeline used for fitting. No file path or private file is exported.
"""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
import json

import numpy as np
from playwright.sync_api import sync_playwright

from sources import fonts, ROOT, hash_of
from tip_dev import DEV
from tip_harvest import FAMILIES
from tip_reference import builtin
from tip_web import OUT

CHECK = """async ([ref,name])=>{
  const file=document.querySelector('#publicFont').files[0];
  const {seen,samples}=await observeHand(file,0);
  const r=await makeReference(samples,ref.sans,name);
  const h=await pen.add({id:"computed",...r.sample});
  const d=await pen.add({id:"reference",...ref});
  const chars="木小水春日語農線寺森飯機明海白博士花森牛家筆試作";
  await book.need(chars);
  let best=0,total=0,count=0,diff=0;
  for(const c of new Set(chars)){
    const queries=book.get(c,h.sans)[1].map(v=>queryFor(v,0));
    if(!queries.length)continue;
    const a=pen.infer(h,queries),b=pen.infer(d,queries);
    const pa=pen.polish(h,queries,a,.57),pb=pen.polish(d,queries,b,.57);
    for(const [j,arc] of a.entries()){
      const ds=arc.map((v,t)=>Math.hypot(v[0]-b[j][t][0],v[1]-b[j][t][1]));
      best=Math.max(best,...ds);total+=ds.reduce((a,b)=>a+b);count+=ds.length;
      if(pa[j].ok!==pb[j].ok||pa[j].segments!==pb[j].segments||pa[j].knots.length!==pb[j].knots.length)diff++;
    }
  }
  return {seen,samples,shapes:{arcs:count/97,mean:total/count,maximum:best,changedDecisions:diff},
    corners:Math.max(...h.joins.map((v,i)=>Math.abs(v-d.joins[i])))};
}"""


def compare(root, page, name, index):
    file = fonts(root)[name]
    page.locator("#publicFont").set_input_files(file)
    face = builtin(
        root,
        name,
        "Reference",
        index >= 14
        if index < len(FAMILIES)
        else name not in ("YujiSyuku-Regular", "NewTegomin-Regular", "KleeOne-Regular"),
    )
    result = page.evaluate(CHECK, [face, name])
    path = root / "nibs" / ("data" if index < len(FAMILIES) else "dev") / (name + ".npz")
    with np.load(path) as f:
        labels = f["row"]
        target = f["target"]
        feat = f["feat"]
    links = {
        (chr(cp), int(i), int(k)): j for j, (cp, split, k, i, *_) in enumerate(labels) if split == 4
    }
    found = {(s["c"], s["stroke"], s["kind"]): s for s in result["samples"]}
    errs = []
    shift = []
    for key in sorted(set(links) & set(found)):
        a, b = links[key], found[key]
        errs.append(np.linalg.norm(np.array(b["arc"]) - target[a], axis=1).mean())
        shift.append(np.linalg.norm(np.array(b["f"][:2]) - feat[a, :2]))
    assert len(found) == len(result["samples"])
    doc = dict(
        sha=hash_of(file),
        hints=len(result["seen"]),
        available=len(set(k[0] for k in found)),
        reference=len(links),
        candidate=len(found),
        matched=len(errs),
        mean=float(np.mean(errs)),
        worst=float(max(errs)),
        seamMax=float(max(shift)),
        corners=result["corners"],
        output=result["shapes"],
    )
    print(
        name,
        doc["matched"],
        round(doc["worst"], 4),
        round(doc["corners"], 4),
        round(doc["output"]["maximum"], 4),
        doc["output"]["changedDecisions"],
        flush=True,
    )
    return doc


def run(o):
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            page = browser.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(o.page.resolve().as_uri())
            page.wait_for_selector("#workspace")
            page.evaluate("""()=>{
              const f=document.createElement("input");
              f.type="file";f.id="publicFont";document.body.append(f);
            }""")
            meta = page.evaluate("[tipsData.reader.engine,tipsData.reader.parser]")
            rows = {n: compare(o.root, page, n, i) for i, n in enumerate(FAMILIES + DEV)}
        finally:
            browser.close()
    assert not errors, errors
    summary = {k: sum(t[k] for t in rows.values()) for k in ("reference", "candidate", "matched")}
    summary.update(
        worst=max(t["worst"] for t in rows.values()),
        corners=max(t["corners"] for t in rows.values()),
    )
    output = [t["output"] for t in rows.values()]
    n = sum(x["arcs"] for x in output)
    summary["output"] = dict(
        arcs=n,
        mean=sum(x["arcs"] * x["mean"] for x in output) / n,
        maximum=max(x["maximum"] for x in output),
        changedDecisions=sum(x["changedDecisions"] for x in output),
    )
    doc = dict(page=hash_of(o.page), reader=meta[0], parser=meta[1], summary=summary, sets=rows)
    print(summary)
    o.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
    if summary["matched"] != summary["reference"] or summary["matched"] != summary["candidate"]:
        raise ValueError("stroke selection changed")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--out", type=Path, default=OUT.with_name("nibs-hands.json"))
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    run(p.parse_args())

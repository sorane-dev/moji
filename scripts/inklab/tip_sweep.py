"""Run the actual JS/WASM program over the complete alphabet.

This is a build check. It measures the last-resort single-arc safeguard,
not recognizability of characters or absence of inter-stroke collisions.
"""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
import json
from time import monotonic
from playwright.sync_api import sync_playwright

from tip_web import OUT
from sources import ROOT, hash_of

TRAVERSE = """async ([style,first,last])=>{
  const h=pen.hands.get(style),letters=Array.from(tipsData.letters).slice(first,last);
  const soft=intrinsicallySmooth(h);
  await book.need(letters);
  const count=[0,0,0,0],fail=[0,0,0,0],examples=[];
  let active=0,largest=0,curves=0,spikes=0,blocked=0;
  for(const letter of letters){
    const draft=designSlots(pen,h,book.get(letter,h.sans),[],soft?1.01:.57);
    if(draft.cuts.length)active++;
    for(const t of draft.cuts){
      count[t.kind]++;
      if(!t.ok){
        fail[t.kind]++;
        if(examples.length<8)examples.push([letter,t.stroke+1,t.kind]);
      }
      curves+=t.segments;spikes+=t.knots.length;
      largest=Math.max(largest,t.segments);
    }
    const parts=strokePaths(draft,()=>true);
    if(!parts.every(p=>p.length>2&&p.every(Number.isFinite)&&p[0]===p.at(-2)&&p[1]===p.at(-1)))
      throw Error("bad or open contour "+letter);
    if(!parts.length)blocked++;
  }
  return {count,fail,examples,active,largest,curves,spikes,blocked,soft};
}"""


def run(opts):
    t = monotonic()
    result = {}
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=opts.browser, args=["--disable-gpu"])
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(opts.url or opts.page.resolve().as_uri())
        page.wait_for_selector("#workspace", state="visible")
        styles, n, model = page.evaluate(
            "[Array.from(pen.hands.keys()),tipsData.letters.length,tipsData.weights]"
        )
        if opts.limit:
            n = min(n, opts.limit)
        for name in styles:
            totals = {
                "active": 0,
                "blocked": 0,
                "largest": 0,
                "curves": 0,
                "spikes": 0,
                "count": [0] * 4,
                "fail": [0] * 4,
                "examples": [],
            }
            for i in range(0, n, 200):
                q = page.evaluate(TRAVERSE, [name, i, i + 200])
                for key in ("active", "blocked", "curves", "spikes"):
                    totals[key] += q[key]
                totals["largest"] = max(totals["largest"], q["largest"])
                for key in ("count", "fail"):
                    totals[key] = [x + y for x, y in zip(totals[key], q[key])]
                totals["examples"] = (totals["examples"] + q["examples"])[:10]
                totals["soft"] = q["soft"]
            print(
                name,
                n,
                totals["active"],
                totals["fail"],
                totals["largest"],
                totals["blocked"],
                round(monotonic() - t, 1),
                flush=True,
            )
            result[name] = totals
        browser.close()
    if errors:
        raise ValueError(errors[:4])
    record = {"letters": n, "weights": model, "sets": result}
    if not opts.url:
        record["page"] = hash_of(opts.page)
    opts.out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--url")
    p.add_argument("--limit", type=int)
    p.add_argument("--out", type=Path, default=ROOT / "nibs" / "sweep.json")
    run(p.parse_args())

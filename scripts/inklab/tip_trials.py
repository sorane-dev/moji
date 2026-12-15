"""Capture the paths sent to the SVG editor, independently of the exporter.

The raw KAGE stems are decoded offline from the exact same atlas. Only
generated arc coordinates leave the test browser, via local Playwright.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import which
from time import monotonic

from playwright.sync_api import sync_playwright

from tip_web import OUT, WEB
from sources import ROOT, hash_of


READ = """async ([style, letters, policy])=>{
  const h=pen.hands.get(style);
  await book.need(letters);
  return JSON.stringify(letters.map(c=>{
    const threshold=intrinsicallySmooth(h)?1.01:.57;
    let draft;
    if(policy==="editor"){
      state.key=style;state.protect=true;state.soft=true;
      draft=renderPlan(c);
      if(!draft.shapes.every(p=>p.length>2&&p.every(Number.isFinite)&&p[0]===p.at(-2)&&p[1]===p.at(-1)))
        throw Error("invalid output "+c);
    }else{
      draft=designSlots(state.transfer?drawingTool():pen,h,book.get(c,h.sans),[],threshold);
      if(policy!=="plain")draft=keepContacts(draft,state.transfer?drawingTool():pen,h,book.get(c,h.sans),{threshold},policy);
    }
    const ends=draft.cuts.map(t=>[t.layer,t.kind,t.ok?(t.alt):null,t.reason||""]);
    return [c,ends];
  }));
}"""


def run(a):
    a.out.mkdir(parents=True, exist_ok=True)
    t = monotonic()
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=a.browser, args=["--disable-gpu"])
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(a.page.resolve().as_uri())
        page.wait_for_selector("#workspace", state="visible")
        if a.module:
            page.add_script_tag(path=str(WEB / "tip_contacts.js"))
        if a.practice:
            page.evaluate(
                "async()=>{await ensurePractice();state.transfer=true;state.practice=true}"
            )
        elif a.transfer:
            page.evaluate("async()=>{await ensureTransfer();state.transfer=true}")
        names, chars, weights = page.evaluate(
            "[Array.from(pen.hands.values(),h=>[h.id,!!h.sans]),Array.from(tipsData.letters),state.transfer?chosenModel():tipsData.weights]"
        )
        if a.limit:
            chars = chars[: a.limit]
        for i in a.indices:
            name, sans = names[i]
            output = a.out / (name + ".jsonl")
            tmp = output.with_suffix(".tmp")
            with tmp.open("w") as f:
                for j in range(0, len(chars), 100):
                    raw = page.evaluate(READ, [name, chars[j : j + 100], a.policy])
                    for row in json.loads(raw):
                        f.write(
                            json.dumps(
                                row, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                            )
                            + "\n"
                        )
            if errors:
                raise ValueError(errors[:3])
            tmp.replace(output)
            doc = dict(
                weights=weights,
                policy=a.policy,
                page=hash_of(a.page),
                sha=hash_of(output),
                n=len(chars),
                hand=name,
                sans=sans,
            )
            output.with_suffix(".json").write_text(json.dumps(doc, indent=1) + "\n")
            print(name, len(chars), round(monotonic() - t, 1), flush=True)
        browser.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--module", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path, default=ROOT / "nibs" / "plain-trials")
    p.add_argument(
        "--policy", default="plain", choices=["plain", "filter", "retry", "preserve", "editor"]
    )
    p.add_argument("--indices", type=int, nargs="+", default=[0, 6, 3, 5, 8, 1, 2, 4, 7, 9, 10])
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--transfer", action="store_true")
    choice.add_argument("--practice", action="store_true")
    run(p.parse_args())

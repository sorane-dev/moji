"""Record the editor's decisions without passing any target data.

The second step in tip_practice_gallery.py compares these frozen paths
with the four typeset faces. Keep caches outside of the public tree.
"""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
from time import monotonic
import json

from playwright.sync_api import sync_playwright

from sources import ROOT, hash_of
from tip_wide import FONTS
from tip_web import OUT
from tip_labels import CHARS


DRAW = """async ([style,letters])=>{
  const {nib}=await twoLetters(),h=nib.hands.get(style);
  const tools=[await ensureTransfer(),await ensurePractice()];
  const threshold=intrinsicallySmooth(h)?1.01:.57;
  await book.need(letters);
  return JSON.stringify(letters.map(c=>{
    const raw=book.get(c,h.sans);
    const [a,b]=tools.map(tool=>{
      const plan=designSlots(tool,h,raw,[],threshold);
      keepContacts(plan,tool,h,raw,{threshold});
      return plan;
    });
    const output=t=>[t.ok?t.alt:t.end,t.reason||(t.ok?"center":"guard")];
    return [c,b.cuts.map((t,j)=>[t.layer,t.kind,t.f.slice(0,2),t.end,
      output(a.cuts[j]),output(t),Array.from(t.base.code)])];
  }));
}"""


CODES = """async ([style,letters])=>{
  const {nib}=await twoLetters(),h=nib.hands.get(style),tool=await ensurePractice();
  await book.need(letters);
  return JSON.stringify(letters.map(c=>{
    const raw=book.get(c,h.sans);
    const codes=tool.infer(h,raw[1].map(m=>queryFor(m,0)));
    return [c,raw[1].map(([layer],i)=>[layer,Array.from(codes[i].code)])];
  }));
}"""


def draw(o):
    started = monotonic()
    failures = []
    dest = o.root / "nibs/practice" / ("before" if o.codes else "outputs")
    dest.mkdir(exist_ok=True)
    letters = sorted(set(CHARS["extra"]) - {"葼"})
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            page = b.new_page()
            page.on("pageerror", lambda e: failures.append(str(e)))
            page.goto(o.page.resolve().as_uri())
            page.wait_for_selector("#workspace")
            models = page.evaluate(
                "[tipsData.transfer.sha,tipsData.practice.sha,tipsData.extra.atlas]"
            )
            for name, _ in FONTS[:4]:
                path = dest / (name + ".jsonl")
                tmp = path.with_suffix(".tmp")
                with tmp.open("w") as stream:
                    count = 0
                    for start in range(0, len(letters), 64):
                        data = page.evaluate(
                            CODES if o.codes else DRAW, [name, letters[start : start + 64]]
                        )
                        for c, rows in json.loads(data):
                            line = json.dumps([c, rows], ensure_ascii=False, separators=(",", ":"))
                            stream.write(line + "\n")
                            count += len(rows)
                if failures:
                    raise RuntimeError(failures[:3])
                tmp.replace(path)
                path.with_suffix(".json").write_text(
                    json.dumps(
                        dict(sha=hash_of(path), page=hash_of(o.page), models=models, n=count)
                    )
                )
                print(name, count, round(monotonic() - started, 2), flush=True)
        finally:
            b.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--page", type=Path, default=OUT)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--codes", action="store_true", help="also run once before enforcing contacts")
    draw(p.parse_args())

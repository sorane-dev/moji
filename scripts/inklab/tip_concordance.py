"""Check the actual browser code against full precision Python inference."""

from argparse import ArgumentParser
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

import numpy as np
import torch
from playwright.sync_api import sync_playwright

from sources import ROOT
from tip_live import Generator
from tip_matrix import scaffold, format_query, BAND
from tip_web import WEB

SCRIPT = """async ()=>{
const pen=await TipPen.create(tipsData);
const book=await new TipBook(tipsData).open();
const batch=[];
let ms=0;
for(const hand of pen.hands.values()){
  const marks=Array.from("三木水言小寺森").flatMap(c=>book.get(c,hand.sans)[1]);
  const inputs=marks.map((m,i)=>queryFor(m,i+34));
  const start=performance.now();
  const center=pen.infer(hand,inputs);
  const samples=pen.infer(hand,inputs,8);
  ms+=performance.now()-start;
  const motion=inputs.map((_,i)=>[Math.cos(i*1.13)*23,Math.sin(i*1.13)*35]);
  const aimed=tipsData.aim?pen.redirect(inputs,center,motion):null;
  batch.push({id:hand.id,refs:Array.from(hand.refs),inputs,center,samples,aimed,motion});
}
return {batch,ms};
}"""


@torch.inference_mode()
def compare(g, row, control):
    data = row["inputs"]
    kind = np.array([x["kind"] for x in data])
    f = np.array([x["f"] for x in data], dtype=np.float32)
    image = np.array([list(bytes.fromhex(x["ink"])) for x in data], dtype=np.float32)
    noise = torch.tensor([x["noise"] for x in data], dtype=torch.float32)
    z = (
        torch.from_numpy(format_query(f, kind)),
        torch.from_numpy(image / 128.0 - 0.32),
        torch.zeros(len(f), dtype=torch.long),
    )
    r = torch.tensor(row["refs"], dtype=torch.float32).reshape(1, -1, 56)
    refs = r[:, :, :16], r[:, :, 16:], torch.ones(r.shape[:2], dtype=torch.bool)
    results = g.model.draw(z, refs, noise)
    keys = ["center", "samples"]
    if row.get("aimed") is not None:
        from tip_aim import leading, VIEWS

        src = results[0]
        raw = (src.numpy() * g.den) @ g.basis + g.mean
        v = raw.reshape(len(f), -1, 2) * BAND + scaffold(f[:, 3], f[:, 2])
        start = leading(torch.from_numpy(v), torch.tensor(VIEWS)[kind])
        delta = control(z[0], src, start, torch.tensor(row["motion"], dtype=torch.float32))
        results = (*results, src + delta)
        keys.append("aimed")
    dist = []
    for code, key in zip(results, keys, strict=True):
        residual = (code.numpy() * g.den) @ g.basis + g.mean
        result = residual.reshape(len(f), -1, 2) * BAND + scaffold(f[:, 3], f[:, 2])
        dist.append(np.linalg.norm(result - np.array(row[key]), axis=-1))
    return np.stack(dist, axis=-1)


def check(root, model, markup, exe):
    torch.set_num_threads(1)
    g = Generator(root, model)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe, args=["--disable-gpu"])
        try:
            page = browser.new_page()
            with TemporaryDirectory() as tmp:
                if markup.suffix == ".json":
                    site = Path(tmp) / "test.html"
                    program = (WEB / "tip_net.js").read_text()
                    site.write_text(
                        '<!doctype html><meta charset="utf-8"><script id="tip-data" type="application/json">'
                        + markup.read_text()
                        + "</script><script>"
                        + program
                        + "</script>"
                    )
                else:
                    site = markup
                page.goto(site.resolve().as_uri())
                report = page.evaluate(SCRIPT)
        finally:
            browser.close()
    results = []
    control = None
    if report["batch"][0].get("aimed") is not None:
        from tip_aim import Aim
        from blocks import load_weights

        control = load_weights(Aim(), root / "nibs" / "aim" / "model.safetensors", "cpu")
    for row in report["batch"]:
        diff = compare(g, row, control)
        print(row["id"], len(diff), "max", diff.max((0, 1)).round(5))
        results.append(diff)
    z = np.concatenate(results)
    maxerr = z.max((0, 1))
    print(
        "total",
        len(z),
        "mean",
        z.mean((0, 1)).round(6),
        "worst",
        maxerr.round(5),
        "ms",
        round(report["ms"], 1),
    )
    if not np.isfinite(z).all() or max(maxerr) > 0.35:
        raise ValueError("excessive browser deviation")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", default="echo-long")
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    p.add_argument("--page", type=Path, default=Path("presets/ink-lab/nibs.html"))
    a = p.parse_args()
    check(a.root, a.model, a.page, a.browser)

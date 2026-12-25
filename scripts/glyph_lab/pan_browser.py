"""Exercise published CSS and WOFF2 through a browser's actual font stack."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from fontTools.ttLib import TTFont
from playwright.sync_api import sync_playwright

from pan_package import guard
from pan_plan import GROUPS, digest, read, store
from pan_publish import identity


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<meta charset=utf-8><link rel=icon href='data:,'>")
        else:
            super().do_GET()


CHECK = """
async ({family, sample}) => {
  const c = document.createElement('canvas');
  c.width = sample.length * 96;
  c.height = 120;
  const ctx = c.getContext('2d', {willReadFrequently: true});
  let results = [];
  for (const [name, weight] of [[family,400], [family+' VF',300], [family+' VF',400], [family+' VF',700]]) {
    ctx.font = weight+' 92px "' + name + '"';
    let faces = await document.fonts.load(ctx.font, sample);
    if (faces.length !== 1 || faces[0].status !== 'loaded') throw new Error('CSS range count '+faces.length);
    ctx.clearRect(0,0,c.width,c.height);
    ctx.fillText(sample, 3, 87);
    let d = ctx.getImageData(0,0,c.width,c.height).data;
    let total=0, hash=1;
    for (let i=3;i<d.length;i+=4) {
      total += d[i];
      hash = (Math.imul(hash, 31)+d[i])|0;
    }
    results.push([total,hash]);
  }
  return results;
}
"""


def test(browser, root, url, style):
    folder = root / style
    css = folder / ("bunsen-" + style.lower() + "-pancjk.css")
    results = []
    for group in GROUPS:
        spec = identity(style, group)
        for piece in read(folder / (spec["stem"] + ".json"))["pieces"]:
            filename = piece["file"]
            vf = filename.replace(spec["stem"], spec["stem"] + "-VF")
            with TTFont(folder / filename, lazy=True) as face:
                seq = sorted(k for k in face.getBestCmap() if k >= 0x3400)
                selected = [seq[i] for i in (0, len(seq) // 2, -1)] if seq else [0x41, 0x3042, 0x30A2]
            page = browser.new_page()
            files, warnings = [], []
            page.on(
                "response",
                lambda r, files=files: (
                    files.append(r.url.split("/")[-1]) if r.url.endswith(".woff2") else None
                ),
            )
            page.on(
                "console",
                lambda msg, warnings=warnings: warnings.append(msg.text) if "OTS" in msg.text else None,
            )
            try:
                page.goto(url)
                page.add_style_tag(url=url + style + "/" + css.name)
                args = {"family": spec["family"], "sample": "".join(map(chr, selected))}
                values = page.evaluate(CHECK, args)
                guard(
                    sorted(files) == sorted([filename, vf]) and not warnings,
                    f"wrong webfonts {filename} {files} {warnings}",
                )
                reg, light, normal, bold = values
                guard(0 < light[0] < normal[0] < bold[0], f"frozen webfont {filename} {values}")
                guard(reg == normal, f"Regular differs from VF 400 in browser {filename} {values}")
                results.append({"regular": filename, "variable": vf, "sample": selected, "ink": values})
                print("verified", filename, vf, flush=True)
            finally:
                page.close()
    store(folder / "browser.json", {"browser": browser.version, "css": digest(css), "tested": results})


def run(root, executable):
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(root))) as server,
        sync_playwright() as playwright,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(headless=True, executable_path=executable)
            for style in ("Mincho", "Gothic"):
                test(browser, root, f"http://127.0.0.1:{server.server_port}/", style)
            browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--executable", default="/usr/bin/google-chrome")
    run(**vars(parser.parse_args()))

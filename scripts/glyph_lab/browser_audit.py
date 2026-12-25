"""Independent local rendering test with a clean headless Chrome profile.

Use the proof's actual web font, not its FreeType raster cache. A temporary
copy of the original receives a private cmap for the same glyph order. No
paths from that font enter any prediction. This is a rendering test only.
"""

import argparse
import base64
import csv
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from comparison import read
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from highres import ACGJM
from metrics import save_json
from PIL import Image
from prepare import digest
from quality import compare

SIZES = (24, 48, 128)
COLS = 16
PAD = 3
START = 0xF0000
PER_SHEET = 384
TEMPLATE = """<!doctype html><html><head><meta charset=utf-8>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; font-src data:">
</head><body>loading<script>
(async () => {
 const cfg = /*CONFIG*/;
 const font = new FontFace("LocalAudit","url(data:font/otf;base64,/*FONT*/)");
 document.fonts.add(await font.load());
 await document.fonts.ready;
 const results=[];
 for(const s of cfg.sizes) {
   for(let lo=0;lo<cfg.n;lo+=cfg.batch) {
     const count=Math.min(cfg.n-lo,cfg.batch), u=s+2*cfg.pad;
     const canvas=document.createElement("canvas");
     canvas.width=u*cfg.cols;
     canvas.height=u*Math.ceil(count/cfg.cols);
     const context=canvas.getContext("2d", {willReadFrequently:true});
     context.font=s+"px LocalAudit";
     context.textRendering="geometricPrecision";
     context.textBaseline="alphabetic";
     context.fontKerning="none";
     for(let j=0;j<count;j++) {
       const cp=String.fromCodePoint(cfg.start+lo+j);
       const x=(j%cfg.cols)*u+cfg.pad, y=Math.floor(j/cfg.cols)*u+cfg.pad;
       if(Math.abs(context.measureText(cp).width-s)>.1) throw new Error("invalid advance "+(lo+j));
       context.fillText(cp,x,y+.88*s);
     }
     const png=canvas.toDataURL("image/png").split(",")[1];
     if(!png) throw new Error("missing canvas");
     results.push([s,lo,count,png].join(":"));
   }
 }
 document.body.textContent="DONE|"+results.join("|");
})().catch(e => {document.body.textContent="FAILED|"+e;});
</script></body></html>"""


def master(ids):
    data = io.BytesIO()
    with TTFont(ACGJM, recalcTimestamp=False) as font:
        old = font.getReverseGlyphMap()
        if len(ids) != len(set(ids)) or any(x not in old for x in ids):
            raise ValueError("missing or duplicated GJ name")
        cmap = newTable("cmap")
        cmap.tableVersion = 0
        page = CmapSubtable.newSubtable(12)
        page.platformID = 3
        page.platEncID = 10
        page.language = 0
        page.cmap = {START + i: name for i, name in enumerate(ids)}
        cmap.tables = [page]
        font["cmap"] = cmap
        font.save(data)
    return data.getvalue()


def draw(font, n, sizes, chrome):
    conf = {
        "sizes": list(sizes),
        "cols": COLS,
        "n": n,
        "start": START,
        "batch": PER_SHEET,
        "pad": PAD,
    }
    with tempfile.TemporaryDirectory(prefix="gj-proof-") as folder:
        path = Path(folder) / "test.html"
        path.write_text(
            TEMPLATE.replace("/*CONFIG*/", json.dumps(conf)).replace(
                "/*FONT*/", base64.b64encode(font).decode()
            )
        )
        result = subprocess.run(
            [
                chrome,
                "--headless",
                "--disable-gpu",
                "--disable-background-networking",
                "--disable-sync",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
                "--user-data-dir=" + str(path.parent / "profile"),
                "--virtual-time-budget=60000",
                "--dump-dom",
                path.as_uri(),
            ],
            capture_output=True,
            timeout=220,
            check=True,
        )
    status = re.search(b"<body>([^<]+)</body>", result.stdout)
    if not status or not status[1].startswith(b"DONE|"):
        raise ValueError(
            f"missing browser proof: {status[1][:180] if status else result.stderr[-200:]}"
        )
    outputs = {s: np.empty((n, s, s), np.uint8) for s in sizes}
    next_ = {s: 0 for s in sizes}
    over = {s: [] for s in sizes}
    for line in status[1].split(b"|")[1:]:
        a, b, c, png = line.split(b":")
        s, i, k = map(int, (a, b, c))
        u = s + 2 * PAD
        if s not in sizes or next_[s] != i or not 0 < k <= min(PER_SHEET, n - i):
            raise ValueError("out of order canvas")
        with Image.open(io.BytesIO(base64.b64decode(png, validate=True))) as im:
            if im.size != (u * COLS, u * ((k + COLS - 1) // COLS)) or im.mode != "RGBA":
                raise ValueError("invalid alpha sheet")
            alpha = np.asarray(im.getchannel("A"))
        block = (
            alpha.reshape(-1, u, COLS, u).transpose(0, 2, 1, 3).reshape(-1, u, u)[:k]
        )
        center = block[:, PAD:-PAD, PAD:-PAD]
        if not center.any(axis=(1, 2)).all():
            raise ValueError("blank or missing browser tile")
        clipped = block.sum((1, 2)) > center.sum((1, 2))
        over[s].extend((np.flatnonzero(clipped) + i + 1).tolist())
        outputs[s][i : i + k] = center
        next_[s] += k
    if set(next_.values()) != {n}:
        raise ValueError("incomplete canvas")
    return outputs, over


def load_proof(root, name, ids):
    if name == "current":
        folder = root / "terminals/combined"
        record = read(folder / "proposals.json")
        file = folder / "400-before.otf"
        if record["ids"] != ids or record["fonts"]["400"]["before"]["sha256"] != digest(
            file
        ):
            raise ValueError("wrong Bunsen reference")
    else:
        if not re.fullmatch("[a-zA-Z0-9_-]+", name):
            raise ValueError("unexpected local proof")
        folder = root / f"proof-{name}"
        with (folder / "mapping.csv").open(encoding="utf-8", newline="") as f:
            mapping = [
                (r["id"].lower(), int(r["local_pua"].removeprefix("U+"), 16))
                for r in csv.DictReader(f)
            ]
        if mapping != [(x, START + j) for j, x in enumerate(ids)]:
            raise ValueError("misaligned proof map")
        file = folder / "gj-local-preview.woff2"
    return file


def audit(root, names, *, sizes=SIZES, limit=None):
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        raise RuntimeError(
            "install Google Chrome or Chromium to run the browser control"
        )
    version = subprocess.check_output([chrome, "--version"], text=True).strip()
    ids = [r["id"] for r in read(root / "gj/manifest.json")["rows"]]
    population = ids[:limit]
    dest = root / "browser"
    dest.mkdir(exist_ok=True)
    src, over = draw(master(population), len(population), sizes, chrome)
    print(
        version,
        "master",
        len(population),
        {s: len(v) for s, v in over.items()},
        flush=True,
    )
    for name in names:
        font = load_proof(root, name, ids)
        ink, clip = draw(font.read_bytes(), len(population), sizes, chrome)
        data = compare(src, ink, clip, population)
        print(
            name,
            data["passed"],
            [
                (s, round(q["iou"], 6), q["changed"], q["lost"], q["overflow"])
                for s, q in data["sizes"].items()
            ],
            flush=True,
        )
        if limit is None:
            save_json(
                dest / f"{name}.json",
                {
                    "browser": version,
                    "reference": digest(ACGJM),
                    "protocol": digest(Path(__file__)),
                    "font": digest(font),
                    "sizes": list(sizes),
                    "source_clip": {str(s): x for s, x in over.items()},
                    "results": data,
                },
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("names", nargs="+")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    audit(a.root, a.names, limit=a.limit)

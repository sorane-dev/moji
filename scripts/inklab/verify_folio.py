"""Round-trip the book comparison through Chrome and test local generation."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
from zipfile import ZipFile

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

from book_viewer import METHODS
from folio_data import load
from folio_proofs import checked
from historical_type import verify, raster
from sources import ROOT
from studio import create


def validate_offline(root, page, chrome):
    data, _ = load(root, "test", True)
    samples, _ = checked(root, "test")
    sel = np.flatnonzero(data["rep"] == 0)
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome, headless=True, args=["--disable-gpu"])
        q = b.new_page(viewport=dict(width=1220, height=960))
        q.on("pageerror", lambda e: errors.append(str(e)))
        q.on(
            "request",
            lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        q.goto(page.resolve().as_uri())
        q.wait_for_selector(".duet")
        stems = q.evaluate("""async () => {
            async function digest(sheet,n,size){
                const data=new Uint8Array(size*4096);
                for(let i=0;i<size;i++){
                    const pixels=crop(sheet,i,n).getContext("2d").getImageData(0,0,64,64);
                    for(let j=0;j<4096;j++)data[i*4096+j]=255-pixels.data[4*j];
                }
                const h=await crypto.subtle.digest('SHA-256',data);
                return Array.from(new Uint8Array(h),c=>c.toString(16).padStart(2,'0')).join('');
            }
            const sums={reference:await digest(bank,16,112)};
            for(const [k,img] of Object.entries(images))sums[k]=await digest(img,28,476);
            return sums;
        }""")
        assert set(stems) == set(METHODS) | {"reference", "real"}
        for k, v in stems.items():
            raw = (
                data["x"] if k == "reference" else (data if k == "real" else samples[k])["ink"][sel]
            )
            assert sha256(raw.tobytes()).hexdigest() == v, k
        total = q.evaluate("""()=>{
            let count=0;
            for(let i=0;i<21;i++)for(const v of ['kana','kanji']){
                id('pick').value=String(i);id('lang').value=v;draw();
                const n=v==='kana'?20:8;
                if($$('.duet').length!==n||$$('#prompts button').length!==32)throw Error(v+i);
                for(let j=0;j<n;j++){
                    zoom(j);
                    if(!id('zoom').textContent.includes([...pair.chars][j]))throw Error(v+i+j);
                    count++;
                }
            }
            return count;
        }""")
        assert total == 588
        for name in METHODS:
            q.select_option("#method", name)
            for condition in ["gray", "binary", "mass", "fixed_width"]:
                q.select_option("#condition", condition)
                assert not any(s in q.inner_text("#stats") for s in ["undefined", "NaN"])
        q.set_viewport_size(dict(width=375, height=720))
        assert q.evaluate("document.body.scrollWidth<=innerWidth")
        assert not errors, errors
        b.close()
    print(
        "first samples",
        len(stems) - 1,
        len(sel),
        "references",
        112,
        "letter contrasts",
        total,
        flush=True,
    )


def validate_local(root):
    data, _ = load(root, "test")

    # Assemble an input *image* and upload it. The returned images must
    # only include drawings and not the examples themselves.
    def encode(mat):
        f = BytesIO()
        Image.fromarray(255 - mat).save(f, format="PNG")
        return b64encode(f.getvalue()).decode()

    first = data["x"][0]
    sheet = encode(first.reshape(4, 4, 64, 64).transpose(0, 2, 1, 3).reshape(256, 256))
    base = dict(
        kind="folio", text="あいの春山人", steps=12, book="200021869", other="umgy00000", between=1
    )

    def check(obj):
        result = create(root, obj)
        with ZipFile(BytesIO(b64decode(result["zip"]))) as z:
            assert "sheet.png" not in z.namelist()
            assert not any(f.startswith("sample-") for f in z.namelist())
            rec = json.loads(z.read("recipe.json"))
            items = rec["values"]
            assert set(result["svg"]) == {r["file"] for r in items}
            blob = z.read(rec["font"])
            assert b64decode(result["font"]) == blob
            verify(blob, items)
            assert (raster(blob, items, 192).sum((1, 2)) > 0).all()
            with Image.open(BytesIO(z.read("series.png"))) as img:
                w = len(rec["forms"])
                series = 255 - np.asarray(img).reshape(-1, 64, w, 64).transpose(0, 2, 1, 3)
            return series, rec

    x, rec = check(base)
    assert x.shape == (3, 6, 64, 64) and (x[0] != x[2]).mean() > 0.02
    y, _ = check(base | dict(book=base["other"], other=base["book"]))
    assert np.abs(x.astype(int) - y[::-1]).max() <= 1
    z, _ = check(base | dict(amount=0))
    assert np.abs(z.astype(int) - z[:1]).max() <= 1
    _, custom = check(
        dict(
            kind="folio",
            text="あき",
            labels="けせほれかきつとなひめらもやよる",
            sheet=sheet,
            columns=4,
        )
    )
    assert custom["references"][0]["overlap"] == "き"
    _, single = check(dict(kind="folio", text="あい", labels="け", refs=[encode(first[0])]))
    assert single["references"][0]["overlap"] == ""
    for arg in [
        dict(take=17),
        dict(other="xyz"),
        dict(book="x"),
        dict(text=""),
        dict(count=6, between=3),
        dict(sheet=sheet, columns=4),
        dict(method="geometry", favor=0.5),
        dict(guide=float("nan")),
    ]:
        try:
            create(root, base | arg)
        except ValueError:
            continue
        raise AssertionError(list(arg))
    print(
        "conditions",
        rec["positions"],
        "same seeds when reversed, no variation with strength 0, uploads, TTF and validation passed",
        flush=True,
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--file", type=Path, default=Path("presets/ink-lab/books.html"))
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--no-draw", action="store_true")
    a = p.parse_args()
    validate_offline(a.root, a.file, a.chrome)
    if not a.no_draw:
        validate_local(a.root)

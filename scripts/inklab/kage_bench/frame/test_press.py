"""Exercise the visible proof reader, with requests limited to loopback GETs."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from sources import ROOT

from .atlas import check

WALK = """([k,d,h,f])=>{
 const el=q=>document.querySelector(q);
 function choose(field,v){const n=el(field);n.value=v;n.dispatchEvent(new Event('change'));}
 if(el("#key").value!==k)choose("#key",k);
 el('[data-hand="'+h+'"]').click();
 choose("#format",f);choose("#engine",d);
 const at=el("#format").value===f&&el("#engine").value===d;
 const cells=[];
 for(const b of document.querySelectorAll("#scale button")){
   b.click();
   const cards=Array.from(document.querySelectorAll("#pixels .panel"),panel=>{
     const c=panel.querySelector("canvas.actual");
     if(c.width!==Number(b.dataset.size)+6)throw Error("wrong em");
     const rgba=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
     let pixels='';
     for(let i=0;i<rgba.length;i+=4)pixels+=String.fromCharCode(255-rgba[i]);
     return [btoa(pixels),panel.querySelector(".head b").textContent];
   });
   cells.push(cards);
 }
 return [at,cells,Array.from(document.querySelectorAll("#curves .panel path"),p=>p.getAttribute("d").length)];
}"""


def matrix(page, base, uri):
    data = json.loads((base / "bundle.json").read_bytes())
    checks = pixels = 0
    for code, row in data["cases"].items():
        i = data["codes"].index(int(row["cp"].removeprefix("U+"), 16))
        for mode in ("chromium", "firefox", "webkit", "native", "auto"):
            for hand in ("light", "regular", "medium", "gothic"):
                for face in (
                    ["ttf"] if mode == "auto" else ["ttf", "grid", "otf", "plain"]
                ):
                    ok, lines, lengths = page.evaluate(WALK, [code, mode, hand, face])
                    form = hand + "/" + face
                    check(
                        ok
                        and len(lines) == 10
                        and len(lengths) == len(row["items"])
                        and min(lengths) > 60,
                        "control coverage",
                    )
                    source = data["images"][data["aliases"].get(mode, mode)]
                    raw = [
                        base64.b64decode(source[form + "/" + str(t)])
                        for t, _ in enumerate(lengths)
                    ]
                    offset = 0
                    for size, cards in enumerate(lines, 9):
                        n = (size + 6) ** 2
                        for tag, ((b, label), item) in enumerate(
                            zip(cards, row["items"], strict=True)
                        ):
                            part = raw[tag][offset + i * n : offset + (i + 1) * n]
                            check(part == base64.b64decode(b), "glyph shift")
                            if tag:
                                count = sum(
                                    1
                                    for shape, p, *_, action in item["events"][mode]
                                    if shape == form and p == size and action == "lost"
                                )
                                check(
                                    label
                                    == (f"消失 {count}件" if count else "消失なし"),
                                    "incorrect count",
                                )
                            pixels += 1
                        offset += n * len(data["codes"])
                        checks += 1
        print(code, checks, pixels, flush=True)
    check((checks, pixels) == (4760, 12240), "matrix")
    page.goto(uri.split("#")[0] + "#GJ006562")


def run(url, root, editor, engine):
    src = urlparse(url)
    check(
        src.scheme == "file" or src.hostname in ("localhost", "127.0.0.1"),
        "loopback only",
    )
    errors = []
    gateway = f"{src.scheme}://{src.netloc}/"

    def route(r):
        if r.request.method == "GET" and r.request.url.startswith(gateway):
            r.continue_()
        else:
            errors.append(r.request.url[:85])
            r.abort()

    with sync_playwright() as p:
        app = getattr(p, engine).launch(
            executable_path="/usr/bin/google-chrome" if engine == "chromium" else None
        )
        ctx = app.new_context(
            locale="ja-JP",
            reduced_motion="reduce",
            service_workers="block",
            offline=src.scheme == "file",
        )
        ctx.route("**/*", route)
        ctx.on("page", lambda q: q.on("pageerror", lambda e: errors.append(str(e))))
        page = ctx.new_page()
        page.goto(url)
        page.locator("#content").wait_for(timeout=45000)
        check(
            page.locator("#pixels .head b").all_text_contents()
            == ["比較の基準", "消失なし", "消失 2件"],
            "wrong first print",
        )
        if root:
            matrix(page, root, url)
        for width in (320, 390, 982, 1420):
            page.set_viewport_size({"width": width, "height": 910})
            for k in [
                "GJ006562",
                "GJ006632",
                "GJ006127",
                "GJ006644",
                "GJ003737",
                "GJ006613",
                "GJ008371",
            ]:
                page.select_option("#key", k)
                page.click("#map")
                page.click('[data-overlay="on"]')
                page.locator("#list summary").first.click()
                if not page.locator("#list").evaluate("e=>e.open"):
                    page.locator("#list summary").first.click()
                check(
                    page.evaluate(
                        "()=>document.documentElement.scrollWidth<=innerWidth"
                    ),
                    "mobile overflow " + k,
                )
                check(
                    page.locator("#curves .big rect").count() >= 2,
                    f"show area {width}/{k} {page.url} {errors[:2]}",
                )
                page.locator("#next").click()
                check(
                    page.locator("#pixels .head .warn").count() > 0,
                    "wrong alert condition",
                )
        page.select_option("#key", "GJ006562")
        page.click('[data-size="17"]')
        page.click('[data-overlay="on"]')
        page.wait_for_function("() => location.hash.endsWith('/17/zoom/on')")
        value = page.url
        page.reload()
        page.locator("#content").wait_for()
        check(value == page.url and value.endswith("/17/zoom/on"), "not shareable")
        with page.expect_download() as pending:
            page.locator("#edits .tools button").first.click()
        result = json.loads(pending.value.path().read_bytes())
        v = result["studio"]
        check(
            result["review_only"] is True and v["id"].startswith("proof-"), "not proof"
        )
        check(
            hashlib.sha256(v["kage"].encode()).hexdigest()
            == result["id"].split("-")[-1],
            "wrong draft",
        )
        if editor:
            with ctx.expect_page() as nxt:
                page.locator("#edits .open").first.click()
            q = nxt.value
            check(
                q.locator(".kage-textarea").input_value() == v["kage"], "wrong editor"
            )
            q.close()
            page.click("#source")
            page.locator("#pressLink").wait_for()
            page.wait_for_function(
                "() => document.querySelector('#case').value==='GJ006562'"
            )
            page.click("#pressLink")
            page.locator("#content").wait_for()
            check(page.locator("#key").input_value() == "GJ006562", "no return link")
        elif src.scheme == "file":
            check(not page.locator(".open").count(), "local file studio")
        check(not errors, str(errors)[:140])
        print("checked", engine, app.version, editor, src.scheme)
        app.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default=(ROOT / "press.html").resolve().as_uri())
    p.add_argument("--matrix", type=Path)
    p.add_argument("--editor", action="store_true")
    p.add_argument(
        "--engine", choices=("chromium", "firefox", "webkit"), default="chromium"
    )
    a = p.parse_args()
    run(a.url, a.matrix, a.editor, a.engine)

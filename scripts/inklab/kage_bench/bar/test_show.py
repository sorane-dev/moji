"""Recheck every size and mark in the client against full-font and native output."""

import argparse
import base64
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from . import FACES, HOME, pack, require
from .show import figures

SWEEP = """([name,idx])=>{
 const click=(id,k)=>document.querySelector('#'+id+' [data-key="'+k+'"]').click();
 const sel=(id,val)=>{const el=document.getElementById(id);el.value=val;el.dispatchEvent(new Event('change'))};
 const records=[];
 click('index',name);
 for(const face of ['Light','Regular','Medium']){
   click('weight',face);
   sel('mark',idx);
   for(const fmt of ['live','ttf','otf']){
     click('font',fmt);
     if(!document.getElementById("message").hidden)throw Error(document.getElementById("message").textContent);
     const proof=Array.from(document.querySelectorAll("#proofs figure"),e=>[
        e.querySelector("output").textContent, Array.from(e.querySelectorAll("svg path"),p=>p.getAttribute("d")),
        e.querySelector(".more span").textContent
     ]);
     records.push([face,fmt,proof]);
   }
 }
 return records;
}"""

SAMPLES = """([name,items,comparison])=>{
 const click=(id,k)=>document.querySelector('#'+id+' [data-key="'+k+'"]').click();
 const sel=(id,val)=>{const el=document.getElementById(id);if(el.value!==String(val)){el.value=val;el.dispatchEvent(new Event('change'))}};
 const records=[];
 click('index',name);
 sel("compare",comparison);
 let last;
 for(const key of items){
   const [n,face,device,label]=key.split("/");
   if(face!==last)click("weight",face);
   last=face;
   sel("device",device);sel("hint",label);
   for(let size=9;size<=18;size++){
     sel("size",size);
     if(document.getElementById("print").hidden)throw Error(key);
     const pix=Array.from(document.querySelectorAll("#plates .pixels")).slice(0,2).map(c=>{
       const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
       return btoa(String.fromCharCode(...Array.from(pixels).filter((v,i)=>i%4===0).map(i=>255-i)));
     });
     records.push([key,size,pix,document.querySelector("#film button[aria-pressed=true] span").textContent]);
   }
 }
 return records;
}"""


def native(data):
    requests = []
    keys = []
    for n, item in data["cases"].items():
        for i, f in enumerate(FACES):
            keys.append((n, f))
            requests.append(
                pack({"kage": item["kage"], "deps": item["deps"], "weight": i - 1})
            )
    out = subprocess.run(
        [HOME / "open"],
        check=True,
        input="\n".join(requests) + "\n",
        text=True,
        capture_output=True,
    )
    return dict(zip(keys, map(json.loads, out.stdout.splitlines()), strict=True))


def compare_name(page, data, records, name, idx):
    frames = page.evaluate(SWEEP, [name, idx])
    require(len(frames) == len(FACES) * 3, "incomplete sweep")
    for f, label, pics in frames:
        sample = records[name, f]
        site = sample["rooms"][idx] if sample["rooms"] else None
        selected = str(site["index"]) if site else "control"
        require(len(pics) == 3, "no impressions")
        for j, (v, paths, choice) in enumerate(pics):
            edits = sample["trials"][j - 1] if j else []
            dirty = bool(
                site and edits and edits[idx]["report"]["decision"] == "Changed"
            )
            require(
                choice == ("基準" if not j else "変更" if dirty else "元を保持"),
                "wrong decision",
            )
            tag = (name, f, label, idx, j)
            if label == "live":
                expected = [x["path"] for x in sample["layers"]]
                for k, t in enumerate(edits):
                    if t["report"]["decision"] == "Changed":
                        expected[sample["rooms"][k]["index"]] = t["path"]
                require(len(paths) == len(expected), f"missing layers {tag}")
                for a, b in zip(paths, expected, strict=True):
                    if a == b:
                        continue
                    pattern = r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
                    require(
                        re.sub(pattern, "", a) == re.sub(pattern, "", b)
                        and all(
                            abs(float(x) - float(y)) < 1e-6
                            for x, y in zip(
                                re.findall(pattern, a),
                                re.findall(pattern, b),
                                strict=True,
                            )
                        ),
                        f"wrong paths {tag}",
                    )
                if site is None:
                    require(v == "対象外", "closed letter changed")
                    continue
                measure = (
                    edits[idx]["report"]["after"]
                    if dirty
                    else sample["trials"][0][idx]["report"]["before"]
                )
            else:
                view = data["cases"][name]["tests"][f + "/" + label]
                require(paths == [view["ink"][j][2]], f"wrong font path {tag}")
                measure = view["measure"][selected][j]
            require(
                abs(float(v) - measure["diameter"]) < 0.005001, f"wrong width {tag} {v}"
            )
    return len(frames) * 3


def gallery(page, data, quick):
    ref = native(data)
    count = points = 0
    names = list(data["cases"])
    if quick:
        names = names[:6]
    for name in names:
        sites = ref[name, "Regular"]["rooms"]
        for i in range(max(1, len(sites))):
            count += compare_name(page, data, ref, name, i)
        keys = [k for k in data["small"] if k.startswith(name + "/")]
        if quick:
            keys = keys[:1]
        if not keys:
            continue
        modes = ["original", "fixed", "against"] if "controls" in data else ["original"]
        require(
            page.locator("#compare").is_visible() == ("controls" in data),
            "missing comparison",
        )
        for mode in modes:
            samples = page.evaluate(SAMPLES, [name, keys, mode])
            require(len(samples) == len(keys) * 10, "missing settings")
            for k, s, z, label in samples:
                old, new, events = data["small"][k][s - 9]
                if mode != "original":
                    fixed, marks, change = data["controls"][k][s - 9]
                    if mode == "fixed":
                        new, events = fixed, marks
                    else:
                        old, events = fixed, change
                require(z == [old, new], "wrong print " + k)
                expected = {
                    frozenset(): "同じ",
                    frozenset(["lost", "gained"]): "得失あり",
                    frozenset(["lost"]): "消失",
                    frozenset(["gained"]): "改善",
                }
                require(
                    label == expected[frozenset(e[-1] for e in events)],
                    "mislabelled print " + k,
                )
                points += 1
    return count, points


def controls(page):
    def key(group, item):
        page.locator(f'#{group} [data-key="{item}"]').click()

    key("short", "jmj-047991")
    key("weight", "Regular")
    key("font", "ttf")
    key("zoom", "tip")
    page.locator("#overlay").uncheck()
    require(page.locator("[data-witness]").count() == 0, "overlay still visible")
    page.locator("#overlay").check()
    require(page.locator("[data-witness]").count() == 3, "overlay missing")
    page.locator("#route summary").click()
    require("u66f0-04" in page.locator("#steps").text_content(), "wrong source")
    encoded = page.locator("#editor").get_attribute("href").split("#import=")[1]
    draft = json.loads(base64.urlsafe_b64decode(encoded + "==="))
    require("u66f0-04" in draft["deps"] and draft["v"] == 1, "source handoff")
    with page.expect_download() as wait:
        page.locator("#save").click()
    require(
        json.loads(wait.value.path().read_bytes()) == draft,
        "different downloaded definition",
    )
    with page.expect_download() as wait:
        page.locator("#proofs button").last.click()
    svg = wait.value.path().read_text()
    require(
        'viewBox="0 0 1000 1000"' in svg
        and "data-witness" not in svg
        and "<path" in svg,
        "wrong enlargement exported",
    )
    page.locator("#copy").click()
    require(
        page.locator("#font").is_hidden() and page.locator("#print").is_hidden(),
        "edited font claim",
    )
    require(page.locator("#proofs output").last.text_content() == "18.04", "handoff")
    key("short", "bench")
    key("zoom", "all")
    vals = page.locator("#proofs output").all_text_contents()
    page.locator("#cross").fill("65")
    require(page.locator("#proofs output").all_text_contents() != vals, "stale proof")
    page.locator("#join").check()
    require(
        page.locator("#proofs output").all_text_contents() == ["対象外"] * 3,
        "closed gate",
    )
    page.wait_for_function("() => location.hash.endsWith('/108,136,65,4,1')")
    h = page.url
    page.reload()
    page.wait_for_selector("#join")
    require(
        page.url == h
        and page.locator("#join").is_checked()
        and page.locator("#cross").input_value() == "65",
        "lost settings",
    )
    page.locator("#reset").click()
    key("short", "entry")
    page.locator("#text").fill("99:0:0:0:0:200:200:need@5")
    page.locator("#apply").click()
    require(
        "参照先" in page.locator("#message").text_content()
        and page.locator("#trial").is_hidden(),
        "incomplete reference",
    )
    page.locator("#text").fill('{"kage":"<b id=forbidden>bad</b>"}')
    page.locator("#apply").click()
    require(
        not page.locator("#forbidden").count() and page.locator("#trial").is_hidden(),
        "untrusted text",
    )
    page.locator("#sample").click()
    require(
        page.locator("#trial").is_visible() and page.locator("#message").is_hidden(),
        "recovery",
    )
    key("short", "jmj-047991")
    for width in (320, 390, 624, 800, 1024, 1312):
        page.set_viewport_size({"width": width, "height": 915})
        require(
            page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth"),
            "overflow at " + str(width),
        )
    page.locator("#loss").click()
    require("区別できなくなる" in page.locator("#event").text_content(), "missing loss")


def check_page(repo, url, browser, quick, paired=False):
    data, _ = figures(repo, quick, paired)
    errors = []
    allowed = urlsplit(url).netloc

    def guard(route):
        loc = urlsplit(route.request.url)
        if loc.scheme in ("file", "data", "blob") or loc.netloc == allowed:
            route.continue_()
        else:
            errors.append(route.request.url[:109])
            route.abort()

    with sync_playwright() as p:
        kwargs = (
            {"executable_path": os.environ.get("CHROME", "/usr/bin/google-chrome")}
            if browser == "chromium"
            else {}
        )
        b = getattr(p, browser).launch(**kwargs)
        page = b.new_page(
            locale="ja-JP",
            viewport={"width": 1210, "height": 920},
            service_workers="block",
        )
        page.route("**/*", guard)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda m: errors.append(m.text[:280]) if m.type == "error" else None,
        )
        page.set_default_timeout(12000)
        page.goto(url)
        page.wait_for_selector("#proofs svg")
        require(page.locator("#index button").count() == 34, "index")
        print(browser, b.version, *gallery(page, data, quick), flush=True)
        controls(page)
        if paired:
            page.locator("#compare").select_option("against")
            page.locator("#loss").click()
            page.wait_for_function(
                """()=>location.hash.endsWith('/'+['device','hint','size','compare'].map(v=>document.getElementById(v).value).join('/'))"""
            )
            require(
                "区別できなくなる" in page.locator("#event").text_content(),
                "missed counterexample",
            )
            expected_event = page.locator("#event").text_content()
            page.reload()
            page.wait_for_selector("#proofs svg")
            page.wait_for_function(
                "()=>document.getElementById('compare').value==='against'"
            )
            require(
                expected_event == page.locator("#event").text_content(),
                f"stale counterexample at {page.url[-98:]} {page.locator('#event').text_content()}",
            )
            for i, (form, verdict) in enumerate(
                [("ttf", "区別できるようになる"), ("otf", "区別できなくなる")]
            ):
                page.locator("#flip a").nth(i).click()
                page.wait_for_function(
                    "s=>document.getElementById('hint').value===s && document.getElementById('size').value==='9'",
                    arg=form,
                )
                require(
                    "白の領域 3（境 64）が" + verdict
                    in page.locator("#event").text_content(),
                    "different GJ001224 impression",
                )
                expect = page.locator("#pinRead").text_content()
                require(
                    ("67 → 63" if form == "ttf" else "62 → 77") in expect,
                    "announced wrong tone",
                )
                cell = page.locator("#plates .pin").first
                cell.press("ArrowLeft")
                require(
                    page.locator("#pinRead").text_content() != expect
                    and page.locator(".pin rect[x='8']").count() == 6,
                    "probe disconnected",
                )
                cell.press("Enter")
                require(
                    page.locator("#pinRead").text_content() == expect,
                    "failed to reset pixel",
                )
                cell.click(position={"x": 2, "y": 2})
                require(
                    page.locator(".pin rect[x='0'][y='0']").count() == 6,
                    "click disconnected",
                )
        b.close()
    require(not errors, repr(errors))
    print("Controls and local edits OK", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo", type=Path)
    p.add_argument("--url", default=(HOME / "export/serif.html").resolve().as_uri())
    p.add_argument(
        "--browser", choices=("chromium", "firefox", "webkit"), default="chromium"
    )
    p.add_argument("--quick", action="store_true")
    p.add_argument("--paired", action="store_true")
    a = p.parse_args()
    check_page(a.repo, a.url, a.browser, a.quick, a.paired)

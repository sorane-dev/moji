#!/usr/bin/env python3
"""Verify the portable book or localhost site without writing review data."""

import argparse
import base64
import json
from pathlib import Path
from urllib.parse import urlsplit

from definition_draft import digest
from playwright.sync_api import sync_playwright


def audit(args, url):
    parsed = urlsplit(url)
    if not parsed.scheme:
        url = Path(url).resolve().as_uri()
    parsed = urlsplit(url)
    offline = parsed.scheme == "file"
    assert offline or (
        parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
    )
    origin = parsed.scheme + "://" + parsed.netloc
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=args.chrome, args=["--disable-gpu"]
        )
        page = browser.new_page(
            viewport={"width": 1360, "height": 1030}, service_workers="block"
        )

        def local(route):
            req = route.request
            if req.method != "GET" or not req.url.startswith(origin + "/"):
                errors.append((req.method, req.url[:80]))
                route.abort()
            else:
                route.continue_()

        page.route("**/*", local)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "response", lambda r: errors.append(r.url[:90]) if r.status >= 400 else None
        )
        page.set_default_timeout(10000)
        page.goto(url, wait_until="networkidle")
        page.locator("#page").wait_for()
        assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
        if args.screens:
            args.screens.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=args.screens / "proofs.png")
        # Visit every proposal via the actual URL handler. Also exercise
        # both export grids and all hands for actionable candidates.
        result = page.evaluate("""async () => {
          const get=id=>document.getElementById(id), changed=el=>el.dispatchEvent(new Event('change'));
          const all = sheets.meta.index;
          const answers=[];
          let pairs=0, figures=0;
          for(const [id,offers] of Object.entries(all)) {
            figures++;
            for(const [tile,category] of offers){
              const h='#'+id+'-'+tile;
              if(location.hash!==h)location.hash=h;
              for(let i=0;i<200 && (get("title").textContent!==id||+get("choice").value!==tile); i++)
                await new Promise(ok=>setTimeout(ok,6));
              if (get("title").textContent!==id || +get("choice").value!==tile) throw Error("route "+h);
              if(sheets.meta.origins){
                const url=new URL(get('sourceFile').href);
                if(get('registry').hidden||url.origin!=="https://www.digital.go.jp"||!/^#page=[0-9]+$/.test(url.hash)) throw Error("missing origin "+h);
                if(id==="GJ006562"&&(url.hash!=="#page=619"||!get("pua").textContent.includes("10BDD0")||!get("place").textContent.includes("24行目・左から2列目")))throw Error("wrong row "+h);
              }else if(!get('registry').hidden||get('sourceFile').hasAttribute("href"))throw Error("unverified source "+h);
              const draft=get('draft');
              if(draft.hasAttribute('href')!==(category==="stable")||draft.hidden!==(category!=="stable"))throw Error('bad permission '+h);
              if(category==="stable")answers.push([id,draft.href,get("edited").textContent]);
              if (get("matrix").rows.length!==8)throw Error('missing proof '+h);
              const verify=()=>{
                for (const g of ['before','after','zoomL','zoomR']){
                  const p=get(g).querySelector('path');
                  if (!p.getAttribute("d") || !p.getBBox().width || p.getBBox().height<=0)throw Error("empty figure "+h);
                }
                const vb=get("zoomR").viewBox.baseVal;
                if(vb.width<=0||vb.height<=0||vb.x<0||vb.y<0)throw Error("bad zoom "+h);
                if(get("zoomL").getAttribute("viewBox")!==get("zoomR").getAttribute("viewBox"))throw Error("different crops");
                pairs++;
              };
              if(category==="stable"){
                for(const hand of get("hand").options) for(const fmt of ["ttf","otf"]){
                  get("hand").value=hand.value;
                  get("format").value=fmt;
                  changed(get("hand"));
                  verify();
                }
              }else verify();
            }
          }
          return {figures,answers,pairs};
        }""")
        for key, link, entry in result["answers"]:
            prefix = "https://moji.sorane.dev" if offline else origin
            assert link.startswith(prefix + "/kage-editor/#import=")
            data = link.split("#import=")[1]
            obj = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
            assert obj["id"] == "proof-" + key + "-" + digest(obj["kage"])[:10]
            assert obj["ref_name"] == key and entry in obj["kage"].split("$")
        tiles = page.evaluate("sheets.meta.summary.native")
        assert result["pairs"] == tiles + 15 * len(result["answers"])
        if args.full:
            assert (
                result["figures"] == 115
                and tiles == 520
                and len(result["answers"]) == 6
            )
            page.locator("#examples button").first.click()
            page.get_by_role("heading", name="GJ006562").wait_for()
            with page.expect_download() as event:
                page.locator("#save").click()
            data = json.loads(event.value.path().read_bytes())
            assert (
                data["approved"] is False
                and data["selected"]["draft"]["status_before"] == "needs_review"
            )
            page.locator("#overlay").check()
            assert page.locator("#legend").is_visible()
            if args.screens:
                page.locator(".detail").screenshot(
                    path=args.screens / "proofs-zoom.png"
                )
            page.get_by_role("button", name="CFF で保留").click()
            page.get_by_role("heading", name="GJ008677").wait_for()
            assert page.locator("#format").input_value() == "otf"
            assert page.locator("#hand").input_value() == "light"
            assert not page.locator("#draft").is_visible()
            if args.screens:
                page.screenshot(path=args.screens / "proofs-veto.png")
            page.locator("#overlay").uncheck()
            page.get_by_role("button", name="ゴシックの接続").click()
            page.get_by_role("heading", name="GJ006127").wait_for()
            for size in (320, 375, 430, 620, 760, 786, 960, 1050):
                page.set_viewport_size({"width": size, "height": 926})
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                ), size
                if size == 375 and args.screens:
                    page.screenshot(path=args.screens / "proofs-narrow.png")
        assert not errors, errors[:3]
        print(
            parsed.scheme,
            result["figures"],
            tiles,
            len(result["answers"]),
            result["pairs"],
            flush=True,
        )
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="+")
    parser.add_argument("--chrome")
    parser.add_argument("--screens", type=Path)
    parser.add_argument(
        "--full",
        action="store_true",
        help="also check the published 115-figure experiment",
    )
    options = parser.parse_args()
    for address in options.url:
        audit(options, address)

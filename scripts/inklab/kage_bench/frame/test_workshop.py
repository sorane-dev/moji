"""Render the portable or CSP build without writing any review records.

Checks every trial tile against the separately assembled packets, verifies
Studio imports and keyboard controls, and replays the drawing for every
listed enclosure. Only optional loopback GETs to the local host are allowed.
"""

import json
from argparse import ArgumentParser
from base64 import urlsafe_b64decode
from collections import Counter
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from .atlas import check, read
from .workshop import OUT


def audit(url, screens, editor):
    src = read(OUT / "programs.json")
    atlas = read(OUT / "atlas.json")
    rows = src["cases"]
    sites = atlas["sites"]
    all_ = {}
    for k, v in rows.items():
        all_[k] = {
            "choices": [
                {
                    "index": q["fitIndex"],
                    "patch": bool(q["patch"]),
                    "href": q["link"]["url"] if q["link"] else None,
                }
                for q in v["choices"]
            ],
            "frames": v["frames"],
        }
    origin = urlsplit(url)
    host = origin.scheme + "://" + origin.netloc
    faults = []
    resources = []

    def intercept(route):
        req = route.request
        if req.method == "GET" and (
            req.url.startswith("file:///")
            if origin.scheme == "file"
            else req.url.startswith(host + "/")
        ):
            resources.append(req.url.split("#")[0])
            route.continue_()
        else:
            faults.append(("external", req.url[:100]))
            route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path="/usr/bin/google-chrome", args=["--disable-gpu"]
        )
        ctx = browser.new_context(
            viewport={"width": 1250, "height": 953},
            locale="ja-JP",
            reduced_motion="reduce",
        )
        ctx.route("**/*", intercept)
        p = ctx.new_page()

        def watch(q):
            q.on("pageerror", lambda m: faults.append(("js", str(m)[:192])))

            def report(m):
                if m.type != "error":
                    return
                # Static Studio enters local mode when the private review
                # service is absent. Only these two GETs may return 404.
                place = urlsplit(m.location.get("url", "")).path
                if (
                    editor
                    and q is not p
                    and place in ("/api/reviews/me", "/api/gj/missing")
                    and m.text.endswith("404 (Not Found)")
                ):
                    return
                faults.append(("console", place, m.text[:192]))

            q.on("console", report)

        watch(p)
        p.set_default_timeout(15000)
        p.goto(url)
        p.locator("#frames .tile").first.wait_for()
        check(p.locator("#case").input_value() == "GJ006632", "wrong default")
        if screens:
            p.screenshot(path=str(OUT / "wide.png"), animations="disabled")
        p.locator("#zoom").click()
        p.locator("#caseTitle").evaluate("e=>e.scrollIntoView()")
        if screens:
            p.screenshot(path=str(OUT / "zoom.png"), animations="disabled")
        p.locator("#onion").click()
        check(p.locator("#glyphs .picture svg path").count() == 7, "overlay")
        for width in (320, 375, 768, 1024, 1336):
            p.set_viewport_size({"width": width, "height": 946})
            check(
                p.evaluate("document.documentElement.scrollWidth") == width,
                f"viewport {width}",
            )
        p.locator("#onion").click()
        p.locator("#zoom").click()
        print("cases", flush=True)
        counts = Counter()
        for c, payload in all_.items():
            p.select_option("#case", c)
            p.wait_for_function(
                "k=>document.getElementById('where').textContent.includes(k)", arg=c
            )
            result = p.evaluate(
                """([c,o])=>{
              let tests=0,drawn=0;
              function select(s,value){
                const e=document.getElementById(s);
                e.value=value;
                e.dispatchEvent(new Event("change"));
              }
              const paths=()=>[...document.querySelectorAll("#glyphs .picture svg path")].map(x=>x.getAttribute("d"));
              let n=o.choices.length;
              for(let j=0;j<n;j++){
                const q=o.choices[j];
                select('version',String(j));
                const link=document.getElementById('studio');
                if(Boolean(q.href)===!link.hidden){
                  if(q.href&&!link.href.endsWith(q.href))throw Error("other draft");
                }else throw Error("wrong decision");
                for(const [setting,v] of Object.entries(o.frames)){
                  const [hand,fmt]=setting.split("/");
                  select('style',hand);
                  document.querySelector('[data-format="'+fmt+'"]').click();
                  const sample=[0,n+1+q.index,q.index+1,q.patch?j+1:2-q.index];
                  const real=paths();
                  if(real.length!==4||sample.some((k,i)=>v[k+2]!==real[i]))throw Error(c+" "+setting+" "+j);
                  tests++;drawn+=real.length;
                }
              }
              return{tests,drawn};
            }""",
                [c, payload],
            )
            counts.update(result)
        print("tiles", counts, flush=True)
        # Deep-link replay, real keyboard input, and storage confined to this context.
        p.goto(url + "#GJ006632/57347/gothic/ttf/17,105,49")
        p.wait_for_function(
            '()=>document.querySelector("#zoom").getAttribute("aria-pressed")==="true"'
        )
        p.reload()
        p.locator("#glyphs .picture").first.wait_for()
        check(
            p.locator("#glyphs svg").first.get_attribute("viewBox") == "17 105 49 49",
            "wrong crop after reload",
        )
        p.locator("#zoom").focus()
        p.keyboard.press("Enter")
        check(p.locator("#zoom").get_attribute("aria-pressed") == "false", "keyboard")
        p.locator("#box").evaluate("v=>v.scrollIntoView()")
        if screens:
            p.screenshot(path=str(OUT / "feet.png"))
        p.locator("#siteFilter").select_option("all")
        for hand, source in enumerate(sites):
            p.locator(f'[data-hand="{hand}"]').click()
            check(p.locator("#site option").count() == len(source), "missing enclosure")
            for plan in ("after", "tag"):
                p.select_option("#plan", plan)
                # Read in small batches to avoid monopolizing the UI.
                for pos in range(0, len(source), 38):
                    window = source[pos : pos + 38]
                    data = [[q["i"], atlas["letters"][q["c"]]] for q in window]
                    p.evaluate(
                        """([from,hand,plan,proofs])=>{
                       proofs.forEach(([i,letter],j)=>{
                         const e=document.getElementById('site');
                         e.value=String(from+j);
                         e.dispatchEvent(new Event("change"));
                         const panels=[...document.querySelectorAll('#frames .full svg')];
                         if(panels.length!==3)throw Error("missing trial");
                         for(let k=0;k<3;k++){
                           const expected=letter.paths.slice();
                           const use=k&&(plan==="tag"||(k===1?letter.fixed:letter.allowed)[hand]);
                           if(use)for(const f of letter.corners)f.stems.forEach((s,x)=>{expected[s]=f.hands[hand].paths[k-1][x];});
                           const actual=[...panels[k].querySelectorAll("path")].map(x=>x.getAttribute("d"));
                           if(expected.length!==actual.length||actual.some((v,q)=>v!==expected[q]))throw Error("wrong enclosure");
                         }
                       });
                    }""",
                        [pos, hand, plan, data],
                    )
            p.select_option("#siteFilter", "worse")
            check(
                p.locator("#site option").count()
                == atlas["summary"][hand]["before"]["worse"],
                "missing failures",
            )
            p.select_option("#siteFilter", "all")
            print("pair views", hand, len(source), flush=True)
        p.locator("#blind").click()
        p.locator(".selectDrawing").first.click()
        p.locator("#advance").click()
        p.locator("#draw").click()
        p.reload()
        p.wait_for_function(
            '()=>document.querySelector("#voteCount").textContent.includes("2件")'
        )
        p.locator("#votes summary").click()
        with p.expect_download() as ctxdown:
            p.locator("#download").click()
        choices = read(ctxdown.value.path())["votes"]
        check(len(choices) == 2 and choices[1]["picked"] == 3, "cannot replay votes")
        p.locator("#reset").click()
        p.locator("#confirm").click()
        check(p.locator("#voteCount").text_content() == "（0件）", "test reset")
        # Ensure even the selected local import never targets a public catalog ID.
        tested = set()
        for c, r in rows.items():
            for trial in r["choices"]:
                if not trial["link"]:
                    continue
                urlpath = trial["link"]["url"]
                suffix = urlpath.split("#import=")[1]
                obj = json.loads(urlsafe_b64decode(suffix + "==="))
                check(
                    obj["id"].startswith("proof-" + c + "-")
                    and obj["kage"] == trial["patch"]["kage"],
                    "wrong draft import",
                )
                check(obj["id"] not in tested, "duplicate ID")
                tested.add(obj["id"])
                if editor:
                    q = ctx.new_page()
                    watch(q)
                    q.goto(host + urlpath, wait_until="networkidle")
                    check(
                        q.locator(".kage-textarea").input_value() == obj["kage"],
                        "studio round trip",
                    )
                    gothic = obj["style"] == "gothic"
                    check(
                        q.locator(".ink-trigger").is_disabled() == gothic,
                        "wrong import style",
                    )
                    if gothic:
                        q.get_by_role("button", name="文選明朝 (v6)").click()
                    q.locator(".ink-trigger").click()
                    check(
                        q.locator("dialog.ink-proof svg").count() == 2, "studio proof"
                    )
                    check(
                        q.locator(".kage-textarea").input_value() == obj["kage"],
                        "trial must leave the draft intact",
                    )
                    q.close()
        check(len(tested) == src["stats"]["single"], "draft count")
        ctx.close()
        browser.close()
        check(not faults, str(faults[:3]))
        print(
            "drafts",
            len(tested),
            "studio",
            editor,
            "resources",
            len(resources),
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--server")
    p.add_argument("--editor", action="store_true")
    p.add_argument("--screens", action="store_true")
    a = p.parse_args()
    url = a.server or (OUT / "workshop.html").resolve().as_uri()
    if a.server:
        check(urlsplit(url).hostname in ("127.0.0.1", "localhost"), "local server only")
    check(not a.editor or a.server, "need local Studio")
    audit(url, a.screens, a.editor)

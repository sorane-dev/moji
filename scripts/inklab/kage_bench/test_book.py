"""Exercise every sheet, choice and diagram in Chrome. No external requests."""

from argparse import ArgumentParser
import json
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


WALK = """() => {
  const $=id=>document.getElementById(id);
  const list=id=>Array.from($(id).options,e=>e.value);
  function choose(id,v) {
    $(id).value=v;
    $(id).dispatchEvent(new Event('change',{bubbles:true}));
  }
  function check(ok,id){ if (!ok) throw Error(String(id)); }
  let paths=0,letters=0,edits=0,pairs=0,hints=0;
  function shapes(id,n){
    check($(id).querySelectorAll("svg").length===n,id);
    for(const e of $(id).querySelectorAll("path")){
      const d=e.getAttribute("d");
      check(/^M/.test(d)&&!/undefined|NaN|Infinity/.test(d),d.slice(0,40));
      const b=e.getBBox();
      check(b.width>0&&b.height>0,id);
      paths++;
    }
    check(!/undefined|NaN|Infinity/.test(document.querySelector("main").textContent.slice(0,7000)),id);
  }
  $("overlay").click();$("contact").click();
  check($("sheets").querySelectorAll("clipPath").length===2,"overlay");
  let markers=0;
  for(const c of list("letter")){
    choose("letter",c);
    for(const m of list("method")){
      choose("method",m); shapes("sheets",3);
      check($("contact").disabled===!["balanced","guarded"].includes(m),m);
      markers+=$("sheets").querySelectorAll("circle").length;
      letters++;
    }
  }
  check(markers>0,"missing protections");
  $("patchDiff").click();
  for(const k of list("candidate")){
    choose("candidate",k);
    for(const m of list("format")){
      choose("format",m);
      for(const w of list("profile")){
        choose("profile",w);
        shapes("editHero",4);
        check($("siteText").textContent.includes(k)&&$("grids").children.length===7,k);
        check($("raw").querySelectorAll("strong").length>=2,k);
        edits++;
      }
    }
  }
  $("zoom").click();shapes("editHero",2);
  for(const pair of list("ivsPair")){
    choose("ivsPair",pair);
    for(const w of list("ivsWeight")){
      choose("ivsWeight",w);
      check($("ivsModel").disabled===(w==="regular"),pair);
      for(const m of (w==="regular"?["balanced"]:list("ivsModel"))){
        choose("ivsModel",m);shapes("ivsHero",3);
        check($("ivsHero").querySelectorAll("clipPath").length===1,pair); pairs++;
      }
    }
  }
  for(const w of list("hintStyle")){
    choose("hintStyle",w);
    for(const c of list("hintChar")){
      choose("hintChar",c);
      for(let i=9;i<=18;i++){
        choose("size",i);
        check($("ppem").value===i+" ppem",i);
        const imgs=$("hintHero").querySelectorAll("canvas");
        check(imgs.length===8,i);
        for (let j=0;j<8;j+=2){
          const a=imgs[j],b=imgs[j+1];
          check(a.width===b.height&&a.width>0&&a.toDataURL()===b.toDataURL(),c);
          const pixels=a.getContext("2d").getImageData(0,0,a.width,a.height).data;
          check(pixels.some(v=>v!==255),c);
        }
        hints++;
      }
    }
  }
  return {letters,markers,edits,pairs,hints,paths};
}"""


def run(browser, src, snapshots=None):
    url = src if src.startswith("http") else Path(src).resolve().as_uri()
    net = urlsplit(url)
    assert net.scheme == "file" or (
        net.scheme == "http" and net.hostname in ("localhost", "127.0.0.1")
    )
    context = browser.new_context(viewport={"width": 1220, "height": 958}, reduced_motion="reduce")
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)

    def only_local(route):
        request = route.request.url.split("#")[0]
        if (
            request == url
            or (net.scheme == "http" and url.endswith("/kage/") and request == url + "kage.js")
            or request.startswith(("blob:", "data:"))
        ):
            route.continue_()
        else:
            errors.append(request)
            route.abort()

    context.route("**/*", only_local)
    if net.scheme == "file":
        context.set_offline(True)

    def load(anchor=""):
        page.goto(url + anchor)
        page.wait_for_selector("#message[hidden]", state="attached", timeout=6000)
        page.evaluate("document.fonts.ready")

    def shot(name, w=1220, h=958, anchor=None):
        if not snapshots:
            return
        page.set_viewport_size(dict(width=w, height=h))
        if anchor:
            page.locator("#" + anchor).evaluate("e=>e.scrollIntoView()")
        page.screenshot(path=snapshots / (name + ".png"))

    load()
    for name, n in [("letter", 48), ("candidate", 67), ("ivsPair", 30), ("hintChar", 16)]:
        actual = page.locator("#" + name + " option").count()
        assert actual == n, (name, actual)
    shot("kage")
    shot("kage-review", 1220, 1115, "edits")
    shot("kage-ivs", 1220, 782, "variants")
    shot("kage-small", 1220, 840, "pixel")
    shot("kage-phone", 375, 844, "edits")
    page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
    for w in (320, 360, 375, 412, 580, 600, 768, 834, 1024, 1220, 1590):
        page.set_viewport_size(dict(width=w, height=900))
        wide = page.evaluate("document.documentElement.scrollWidth")
        assert wide == w, (wide, w)
        for button, verdict in zip(
            page.locator("#exampleEdits button").all(), ("全条件", "描画で", "新たな"), strict=True
        ):
            button.click()
            assert page.locator("#verdict").inner_text().startswith(verdict)
    page.locator("#exampleEdits button").first.click()
    with TemporaryDirectory() as folder:
        with page.expect_download() as event:
            page.locator("#draft").click()
        dest = Path(folder) / "result.json"
        event.value.save_as(dest)
        data = json.loads(dest.read_bytes())
        assert data["kind"] == "inklab-review-only" and data["status"] == "unapproved"
        item = data["entry"]
        assert item["gj"] == "GJ006562" and item["gate"]["strict"]
        assert "paths" not in item and item["edit"]["shift"] == [0, -1.5]
    counts = page.evaluate(WALK)
    assert [counts[k] for k in ("letters", "edits", "pairs", "hints")] == [240, 536, 150, 320]
    page.goto("about:blank")
    load("#edits")
    assert abs(page.locator("#edits").bounding_box()["y"]) < 20
    assert not errors, errors[:4]
    context.close()
    print(net.scheme, counts, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("pages", nargs="+")
    p.add_argument("--screens", type=Path)
    p.add_argument("--browser", default=which("google-chrome") or which("chromium"))
    opts = p.parse_args()
    if opts.screens:
        opts.screens.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as agent:
        b = agent.chromium.launch(executable_path=opts.browser, args=["--disable-gpu"])
        print(b.version)
        for i, url in enumerate(opts.pages):
            run(b, url, None if i else opts.screens)
        b.close()

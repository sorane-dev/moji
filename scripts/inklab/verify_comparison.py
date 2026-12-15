"""Decode all sheets offline. Check actual displayed scores and a dummy panel.

Synthetic clicks verify software, never count as human data. No answers are
retained beyond the temporary directory, including the test download.
"""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from PIL import Image

from compare_book import PAGE
from compare_panel import allocation, check, tally
from sources import ROOT, CHARS, hash_of
from verify_field import browser

HASHES = """async () => {
    const c=canvas('check');c.width=c.height=1024;
    const ctx=c.getContext('2d',{willReadFrequently:true}),d=new Uint8Array(1024*1024);
    const result=[];
    for(let b=0;b<DATA.blocks.length;b++){
      ctx.drawImage(await photo(b*64),0,0);
      const pixels=ctx.getImageData(0,0,1024,1024).data;
      for(let j=0;j<d.length;j++)d[j]=pixels[j*4];
      const digest=await crypto.subtle.digest('SHA-256',d);
      result.push(Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join(''));
    }
    return result;
}"""


def finish(page):
    page.wait_for_selector("#board[aria-busy=false]")
    if page.inner_text("#warning"):
        raise ValueError(page.inner_text("#warning"))


def inspect(q, page, tmp):
    q.goto(page.resolve().as_uri() + "?char=申")
    finish(q)
    assert "眒" in q.inner_text("#from")
    assert q.locator("#board article").count() == 6
    assert q.inner_text("#board [data-key=before] .capt em") == "照合 田"
    assert q.inner_text("#board [data-key=draw] .capt em") == "照合 申"
    assert q.inner_text("#numbers tr.main td:nth-child(2)") == "0.7103"
    sizes = []
    for i in [0, 1, 2, 3]:
        q.select_option("#face", index=i)
        q.select_option("#filter", "adopted")
        finish(q)
        assert q.inner_text("#population") == "117字"
        q.select_option("#order", "restore")
        finish(q)
        assert q.evaluate("delta(current,'before')>=.35")
        q.click("#more")
        assert q.locator("#letters button").count() == 37
        q.fill("#find", "U+675C")
        q.press("#find", "Enter")
        finish(q)
        assert "杜" in q.inner_text("#info") and q.inner_text("#population") == "633字"
        for mode in ["binary", "over", "ink"]:
            q.click("[data-view=" + mode + "]")
            finish(q)
            if mode != "binary":
                continue
            score = q.evaluate("""()=>{
             const maps=Array.from($('board').querySelectorAll('canvas'),c=>c.getContext('2d').getImageData(0,0,128,128).data);
             return maps.map((d,i)=>{
              let a=0,b=0;
              for(let j=0;j<d.length;j+=4){
                if(d[j]!==0 && d[j]!==255)throw Error('not binary');
                const u=d[j]===0,v=maps[2][j]===0;
                a+=u&&v;b+=u||v;
              }
              return Math.abs(a/b-byCut()[methods[i]].iou[current]);
             })
            }""")
            assert max(score) < 0.000001
        q.select_option("#filter", "overlap")
        finish(q)
        sizes.append(q.inner_text("#population"))
    assert sizes == ["12字"] * 4
    with q.expect_download() as d:
        q.click("#export")
    d.value.save_as(tmp / "example.png")
    with Image.open(tmp / "example.png") as f:
        assert f.size == (1280, 390)
    q.set_viewport_size(dict(width=375, height=740))
    q.click("#measures summary")
    assert q.evaluate("document.body.scrollWidth<=innerWidth+1")
    q.set_viewport_size(dict(width=1240, height=920))
    return dict(faces=4, methods=6, overlap=12, download=True)


def mock(q, page, tmp, stamp):
    q.goto(page.resolve().as_uri() + "?study")
    q.wait_for_selector("#begin")
    assert not q.is_visible("#desk")
    assert q.locator("#desk canvas").count() == 0
    for seed in (1, 847624, 999999999):
        plans = q.evaluate("seed=>[0,1,2,3].map(k=>allocation(seed,k,96))", seed)
        for group, plan in enumerate(plans):
            truth = allocation(seed, group, 96, CHARS["test"])
            assert [dict(row, char=CHARS["test"][row["index"]]) for row in plan] == truth
            assert len(set(row["index"] for row in plan)) == 96
            for name in ("draw", "press", "kage", "target"):
                assert sum(x["methods"] == [name] for x in plan) == 12
            assert sum(x["methods"][0] == "draw" for x in plan[48:]) == 24
        for cases in zip(*plans, strict=True):
            assert len({(t["index"], t["face"]) for t in cases}) == 1
            if cases[0]["type"] == "read":
                assert len(set(t["methods"][0] for t in cases)) == 4
            else:
                assert sum(t["methods"][0] == "draw" for t in cases) == 2
    q.fill("#seed", "847624")
    q.select_option("#group", "D")
    q.click("#begin")
    q.wait_for_selector("#reply:enabled")
    assert q.is_disabled("#look")
    q.fill("#reply", "二字")
    q.click("#nextAnswer")
    assert q.inner_text("#warning") and q.inner_text("#progress") == "1 / 32"
    for i in range(16):
        q.wait_for_selector("#reply:enabled")
        assert q.locator("#stimulus canvas").count() == 1
        if i % 2:
            q.click("#unknown")
        else:
            q.fill("#reply", "山")
            q.press("#reply", "Enter")
    for i in range(16):
        mode = ["left", "right", "same", "unknown"][i % 4]
        q.wait_for_selector("#choice:not([hidden]) button:enabled")
        assert q.locator("#showrefs canvas").count() == 16
        assert q.locator("#stimulus canvas").count() == 2
        q.click("[data-vote=" + mode + "]")
    q.wait_for_selector("#finish:not([hidden])")
    with q.expect_download() as d:
        q.click("#answers")
    path = tmp / "dummy.json"
    d.value.save_as(path)
    data = check(json.loads(path.read_text()), stamp)
    assert not data["viewed"] and data["group"] == 3 and data["count"] == 32
    assert data["answers"][0]["answer"] == "山"
    agg = tally([path], page)["groups"][0]
    assert agg["position"] == dict(left=4, right=4, same=4, unknown=4)
    data["answers"][0]["index"] += 1
    try:
        check(data, stamp)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted corrupt schedule")
    q.click("#review button")
    finish(q)
    assert q.input_value("#find") == data["answers"][0]["char"]
    return dict(randomized_sets=12, complete=True, download=True, manual_responses=0)


def main(root, page, chrome, out):
    loc = root / "comparison"
    ref = json.loads((loc / "inventory.json").read_text())
    with browser(chrome) as chrome, TemporaryDirectory() as t:
        ctx = chrome.new_context(viewport=dict(width=1240, height=920), accept_downloads=True)
        errors = []
        ctx.set_offline(True)
        ctx.on(
            "request",
            lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        q = ctx.new_page()
        q.set_default_timeout(6000)
        q.on("pageerror", lambda e: errors.append(str(e)))
        record = dict(
            file=hash_of(page), source=hash_of(loc / "inventory.json"), chrome=chrome.version
        )
        record["display"] = inspect(q, page, Path(t))
        print(record, flush=True)
        record["dummy"] = mock(q, page, Path(t), ref["tiles"])
        print(record["dummy"], flush=True)
        hashes = q.evaluate(HASHES)
        assert hashes == ref["blocks"] and not errors, errors
        record.update(sheets=len(hashes), tiles=ref["photos"], digest=ref["tiles"])
        print(record, flush=True)
        out.parent.mkdir(exist_ok=True, parents=True)
        out.write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=PAGE)
    p.add_argument("--out", type=Path)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = p.parse_args()
    main(a.root, a.page, a.chrome, a.out or a.root / "comparison/web.json")

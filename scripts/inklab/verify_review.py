"""Review, change, undo, reopen and export all available alternate contours."""

from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import zlib

from family_page import PAGE
from family_port import KIT
from sources import ROOT, hash_of
from verify_field import browser
from verify_design_web import read_archive, upload
from verify_forms import take

PROBE = """async style=>{
 const w=engine.review, e=w.styles[style];
 async function fingerprint(arr){
   const raw=await crypto.subtle.digest("SHA-256",arr);
   return Array.from(new Uint8Array(raw),v=>("0"+v.toString(16)).slice(-2)).join("");
 }
 const points=Int16Array.from([...w.chars].flatMap(c=>Array.from(e.alt.get(c))));
 return {heat:await fingerprint(e.maps),points:await fingerprint(points),rank:e.order.join("")};
}"""

FILL = """style=>{
 const w=engine.review,e=w.styles[style];
 const s=newState(style);
 s.focus="声";s.line=w.chars;s.imports=new Map(e.alt);
 s.profile="regular";s.enabled.fill(true);
 checkImports(s.imports);
 replacePage(s);
 if(![...w.chars].every((c,k)=>currentProposal(s,c)===1-e.base[k]))throw Error("wrong branch");
}"""


def exercise(q):
    def click(key):
        q.locator("#" + key).click()

    def choice():
        return q.evaluate("currentProposal(state,chosen())")

    assert q.evaluate("mode==='mincho'&&chosen()==='声'&&$('review').open")
    assert choice() == 1
    assert q.locator("#checkPriority button").count() == 24
    assert q.locator("#checkList option").count() == 237
    assert q.locator("#checkColor").input_value() == "0"

    def observation():
        return q.evaluate("""()=>Array.from(["A","B","C","D"],k=>{
            const el=$("check"+k),x=context(el).getImageData(0,0,el.width,el.height).data;
            let n=0;for(let j=0;j<x.length;j+=4)n+=Math.abs(x[j]-x[j+2])>36;
            return n;
        })""")

    assert observation() == [0, 0, 0, 0]
    q.select_option("#checkColor", "128")
    high = observation()
    q.select_option("#checkColor", "64")
    low = observation()
    assert max(high) > 0 and sum(low) > sum(high)
    assert all(x <= y for x, y in zip(high, low, strict=True))
    q.select_option("#checkColor", "0")
    assert observation() == [0, 0, 0, 0]
    before = q.evaluate("serialize()")
    click("useA")
    assert choice() == 0
    swapped = q.evaluate("serialize()")
    assert swapped["config"]["hints"] == before["config"]["hints"]
    assert "声" in swapped["config"]["line"]
    assert len(swapped["config"]["imported"]) == 1
    click("undo")
    assert q.evaluate("serialize()") == before
    click("redo")
    assert q.evaluate("serialize()") == swapped
    q.evaluate("""()=>{putHint("声",0,0,8,null,true);refresh()}""")
    assert q.locator("#checkFeedback").get_attribute("data-warn") == "true"
    changed = q.evaluate("serialize()")
    click("useB")
    assert choice() == 1 and q.evaluate("state.locals.length+state.imports.size") == 0
    click("undo")
    assert q.evaluate("serialize()") == changed and choice() == 0
    click("checkSwitch")
    assert q.evaluate("mode==='gothic'&&chosen()==='声'") and choice() == 1
    click("checkSwitch")
    assert choice() == 0 and q.evaluate("serialize()") == changed
    click("checkNext")
    assert q.evaluate("chosen()") != "声"
    click("checkPrev")
    assert q.evaluate("chosen()") == "声"
    q.select_option("#checkList", "申")
    assert q.evaluate("chosen()") == "申"
    q.set_viewport_size(dict(width=360, height=760))
    assert q.evaluate("document.body.scrollWidth<=innerWidth")
    click("checkAdd")
    ind = choice()
    original = q.evaluate("state.line")
    click("useA" if ind else "useB")
    assert ind != choice() and original == q.evaluate("state.line")
    click("checkAdd")
    click("checkJump")
    q.set_viewport_size(dict(width=1210, height=940))
    return dict(strong=high, broad=low)


def run(root, file, kit, out, chrome):
    config = json.loads((kit / "review.json").read_text())
    assert config["study"] == hash_of(root / "witness-mix/decision.json")
    assert config["spots"] == hash_of(root / "witness-mix/heat/spots.json")
    with browser(chrome) as b, TemporaryDirectory() as base:
        ctx = b.new_context(viewport=dict(width=1210, height=940), accept_downloads=True)
        ctx.set_offline(True)
        q = ctx.new_page()
        q.set_default_timeout(25000)
        errors = []
        q.on("pageerror", lambda e: errors.append(str(e)))
        ctx.on(
            "request",
            lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        q.goto(file.resolve().as_uri() + "?char=声&review")
        q.wait_for_selector('#bench[aria-busy="false"]')
        evidence = exercise(q)
        counts = {}
        for style, item in config["styles"].items():
            obs = q.evaluate(PROBE, style)
            assert obs["rank"] == item["order"]
            for key in ["heat", "points"]:
                assert sha256(zlib.decompress(b64decode(item[key]))).hexdigest() == obs[key]
            tmp = Path(base) / style
            tmp.mkdir()
            q.evaluate(FILL, style)
            file_out = take(q, "save", tmp / "all.zip")
            raw, stats = read_archive(q, file_out, kit, tmp)
            record = json.loads(raw)
            imports = record["config"]["imported"]
            assert "".join(chr(z["cp"]) for z in imports) == config["chars"]
            assert stats["chars"] == list(map(ord, config["chars"]))
            q.evaluate("begin(mode==='mincho'?'gothic':'mincho')")
            upload(q, "restore", "family.json", raw)
            q.wait_for_selector('#status:text("編集を再開")')
            assert q.evaluate("serialize()") == record

            def count(k):
                return sum(len(z[k]) // 3 for z in imports)

            del stats["chars"]
            counts[style] = dict(
                letters=len(imports),
                points=count("points"),
                places=obs["heat"],
                coordinates=obs["points"],
                **stats,
            )
            print(style, counts[style], flush=True)
        assert not errors, errors
        result = dict(
            file=hash_of(file),
            kit=hash_of(kit / "review.json"),
            study=config["study"],
            spots=config["spots"],
            chrome=b.version,
            export=counts,
            paint=evidence,
        )
        out.write_text(json.dumps(result, ensure_ascii=False, indent=1, allow_nan=False) + "\n")
        print(out, hash_of(out), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--file", type=Path, default=PAGE)
    p.add_argument("--kit", type=Path, default=KIT)
    p.add_argument("--out", type=Path)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    a = p.parse_args()
    run(a.root, a.file, a.kit, a.out or a.root / "witness-mix/web.json", a.chrome)

"""Freeze a local-font trial. Exercise the same file picker as a reader.

The browser receives only the specified card via the public import worker.
The target reader runs separately, without any outline or KAGE input from
the page under test. Only input hashes, decisions and aggregates are public.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from shutil import which
import subprocess
from time import monotonic

from playwright.sync_api import sync_playwright

from sources import fonts, hash_of, HERE, ROOT
from tip_exchange import FACES
from tip_labels import CHARS
from tip_practice_inputs import panel
from tip_press_cache import TRAIN
from tip_site import bundle
from tip_web import OUT

# All named cuts available locally. These three groups are deliberately
# separate. Even the first group may have related designs in other trials.
PICKS = {
    "other": [
        ("KaiseiTokumin-Regular", False),
        ("WDXLLubrifontJPN-Regular", True),
        ("SawarabiGothic-Regular", True),
        ("ZenKakuGothicAntique-Bold", True),
    ],
    "related": [
        ("NotoSerifCJK-Medium", False),
        ("ShipporiMincho-SemiBold", False),
        ("ZenOldMincho-Medium", False),
        ("ZenMaruGothic-Bold", True),
    ],
    "expressive": [
        ("YujiBoku-Regular", False),
        ("ZenAntiqueSoft-Regular", False),
        ("Yomogi-Regular", True),
        ("ZenKurenaido-Regular", True),
    ],
}

# Keep raw coordinates as well as placements. Neither program uses target
# matches. Each arm has its own em placement, as on export.
EVALUATE = """async ([letters,craft])=>{
 const h=hand();
 if(h.id!=="local"||!h.mass)throw Error("Not a local specimen");
 const previous=await preparePress(h,letters,100,personal,true);
 const frames=craft?await preparePress(h,letters,100,personal,"craft"):previous;
 const rows=letters.map((c,j)=>{
   const src=editingRaw(c,h.sans),r=frames[j];
   const a=craft?setPrintFrame(pressDefault(previous[j].tool,h,previous[j].row)):
     setPrintFrame(pressDefault(r.tool.firstProof||r.tool,h,r.row));
   const b=setPrintFrame(pressDefault(r.tool,h,r.row));
   const cuts=src[1].map(([layer,k,f],i)=>{
     const [stroke,,cap]=src[0][layer],before=a.cuts[i],after=b.cuts[i];
     if(![before,after].every(p=>p.stroke===stroke&&p.kind===k))throw Error(c+": correspondence");
     if(!craft&&before.layer!==after.layer)throw Error(c+": different body");
     return [stroke,k,f,openArc(cap),after.f,after.end,
       before.ok?before.alt:null,after.ok?after.alt:null,!!(after.ok&&after.ordered),
       ...(craft?[before.f,before.end]:[])];
   });
   return [c,a.placement,b.placement,cuts];
 });
 const t=frames[0].tool,s=t.sheet;
 return {policy:{sans:h.sans, mass:h.mass, smooth:intrinsicallySmooth(h),
   counts:s?.count, used:s?.usable, programs:s?.programs?.map(Boolean)||[]},rows};
}"""


def schedule(o):
    versions = bundle(o.page)[1]
    inventory = fonts(o.root)
    letters = sorted(set(CHARS["test"]))
    assert len(letters) == 633 and not set(letters).intersection(panel(o.root))
    banned = set(FACES) | {n for n, _ in TRAIN}
    rows = []
    strata = {}
    for label, picks in PICKS.items():
        for name, sans in picks:
            assert name not in banned and name not in strata
            strata[name] = label
            path = inventory[name].resolve()
            rows.append([name, str(path), sans, hash_of(path)])
    spec = dict(letters=letters, fonts=rows)
    policy = dict(
        schema=1,
        level=100,
        count=len(letters),
        sources=[[n, strata[n], s, h] for n, _, s, h in rows],
        letters=sha256("".join(letters).encode()).hexdigest(),
        panel=panel(o.root),
        selection="All default samples, both sheets. First face in collections.",
        pairs="Original KAGE versus independent printed detector. Keep rejections.",
        primary="Four-role mean arc error after rounding. Compare edge to pressure.",
        secondary=[
            "H rise and area",
            "L/R breadth change",
            "hook reach",
            "signed turn sequence and F1",
        ],
        arms=["KAGE", "pressure", "edge"],
        page=hash_of(o.page),
        modules={
            k: versions[k]["sha"] for k in ["practice", "pressure", "edge", "finder"]
        },
        worker=versions["reader"]["parser"],
    )
    if o.craft:
        card = versions["craft"]
        assert not set(letters).intersection(card["letters"])
        policy["schema"] = 2
        policy["panel"] = card["letters"]
        policy["selection"] = "All default samples and the extended print card."
        policy["primary"] = (
            "Four-role mean arc error after rounding. Compare craft to edge."
        )
        policy["arms"] = ["KAGE", "edge", "craft"]
        policy["modules"]["craft"] = card["sha"]
        policy["craft_worker"] = card["parser"]
    return spec, policy


def plan(o):
    spec, policy = schedule(o)
    o.folder.mkdir(parents=True, exist_ok=True)
    for name, obj in [("plan", policy), ("inputs", spec)]:
        path = o.folder / (name + ".json")
        if path.is_file():
            if json.loads(path.read_text()) != obj:
                raise RuntimeError("Trial inputs changed. Use a new directory.")
        else:
            with path.open("x") as f:
                json.dump(obj, f, indent=1, ensure_ascii=False)
                f.write("\n")
    print("control", hash_of(o.folder / "plan.json"))
    return spec


def collect(o, browser, item, letters):
    name, path, sans, sha = item
    start = monotonic()
    q = browser.new_page(viewport=dict(width=1280, height=850))
    errors = []
    q.on("pageerror", lambda e: errors.append(str(e)))
    output = o.folder / (name + ".draft")
    try:
        q.goto(o.page.resolve().as_uri())
        q.wait_for_selector("#workspace")
        q.locator("#openSource").click()
        q.locator("#faceKind").select_option(str(int(sans)))
        q.locator("#faceInput").set_input_files(path)
        q.wait_for_function("""()=>!$("faceAdopt").disabled||$("facePreview").hidden===false||
           /読めません|できません|ありません/.test($("faceStatus").textContent)""")
        if q.locator("#faceAdopt").is_disabled():
            return dict(
                name=name,
                sha=sha,
                rejected=q.locator("#faceStatus").inner_text(),
                reason=q.locator("#faceError").inner_text(),
            )
        assert q.locator("#secondUse").is_checked()
        if o.craft:
            assert (
                q.locator("#faceCraft").is_visible()
                and q.locator("#faceCraft").is_checked()
            )
        elif q.locator("#faceCraft").is_visible():
            q.locator("#faceCraft").uncheck()
        q.locator("#faceAdopt").click()
        q.wait_for_function(
            '()=>!$("popup").open||(!$("faceAdopt").disabled&&$("faceError").textContent!=="")',
            timeout=45000,
        )
        if q.locator("#popup").is_visible():
            assert not errors
            return dict(
                name=name,
                sha=sha,
                rejected="import",
                reason=q.locator("#faceError").inner_text(),
            )
        policy = None
        seen = []
        tmp = output.with_suffix(".draft.tmp")
        with tmp.open("w") as f:
            for i in range(0, len(letters), 48):
                block = q.evaluate(EVALUATE, [letters[i : i + 48], o.craft])
                if policy is None:
                    policy = block["policy"]
                assert policy == block["policy"] and policy["sans"] == sans
                for r in block["rows"]:
                    seen.append(r[0])
                    f.write(
                        json.dumps(
                            r,
                            allow_nan=False,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        )
                        + "\n"
                    )
                if i % 144 == 0:
                    print(name, len(seen), round(monotonic() - start), flush=True)
        assert seen == letters and not errors, (seen[:8], errors[:3])
        tmp.replace(output)
        return dict(
            name=name, sha=sha, policy=policy, archive=hash_of(output), count=len(seen)
        )
    finally:
        q.close()


def run(o):
    spec = plan(o)
    if o.action == "plan":
        return
    if o.action == "read":
        subprocess.run(
            [
                o.node,
                str(HERE / "tip_wide.mjs"),
                str(o.page),
                str(o.folder),
                str(o.first),
                str(o.stride),
                "same",
                str(o.limit),
            ],
            check=True,
        )
        return
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=o.browser, args=["--disable-gpu"])
        try:
            for j, item in enumerate(spec["fonts"][: o.limit or None]):
                if j < o.first or (j - o.first) % o.stride:
                    continue
                log = o.folder / (item[0] + ".draft.json")
                if log.exists() and o.resume:
                    old = json.loads(log.read_text())
                    assert old["sha"] == item[3]
                    if "archive" in old:
                        assert hash_of(log.with_suffix("")) == old["archive"]
                    continue
                record = collect(o, b, item, spec["letters"])
                record["plan"] = hash_of(o.folder / "plan.json")
                log.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
                print(
                    item[0], record.get("archive", record.get("rejected")), flush=True
                )
        finally:
            b.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "draw", "read"])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--folder", type=Path, default=ROOT / "nibs/visiting")
    parser.add_argument("--page", type=Path, default=OUT)
    parser.add_argument(
        "--browser", default=which("google-chrome") or which("chromium")
    )
    parser.add_argument("--node", default="node")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--craft", action="store_true")
    run(parser.parse_args())

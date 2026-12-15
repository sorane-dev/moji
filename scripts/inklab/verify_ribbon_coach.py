"""Run the on-device preset rule and compare saved CFFs on independent texts."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from pathlib import Path
from time import monotonic

import numpy as np

from kana_data import QUERY
from metrics import compare, optical
from panel_context import PLATES, read_json, write
from print_data import Face
from ribbon_external import evaluate, trial
from ribbon_pack import OUT
from ribbon_transfer import DESIGNS
from sources import ROOT, hash_of
from syllable_proof import check
from verify_field import browser
from verify_ribbon_font import panels, script, unbounded
from verify_syllables import connect

COACH = """
async ([letters,raw])=>{
 const x=partition(Uint8Array.from(atob(raw),c=>c.charCodeAt(0)),16384);
 const hand=Object.fromEntries(x.map((a,j)=>[letters[j],a]));
 const start=performance.now();
 const {ranking,best,skipped,support}=await checkSheet(hand,async()=>{});
 return {seconds:(performance.now()-start)/1000,skipped,best,
   tag:ranking[best].plan.k,
   perLetter:Object.fromEntries(support.map(x=>[x.c,x.readings.map(y=>y.score)])),
   table:ranking.map(r=>[r.difference,r.scatter,r.margin])};
}
"""


def study(page, letters, encoded, verification):
    checks = page.evaluate(COACH, [letters, encoded])
    ref = verification["support"]
    approved = evaluate(ref)
    assert checks["best"] == approved["chosen"]
    assert checks["tag"] == list(DESIGNS)[checks["best"]]
    assert set(checks["skipped"]) == {s["c"] for s in ref if "scores" not in s}
    err = 0.0
    for e in ref:
        if "scores" in e:
            a = np.array(checks["perLetter"][e["c"]])
            err = max(err, float(abs(a - np.asarray(e["scores"])[:, 1]).max()))
    assert err < 1e-8
    checks["max"] = err
    del checks["perLetter"]
    return checks


def emit(page, file, plate, data, choice, target, press=None):
    method = script(plate, press).replace(
        "return {seconds,summary,otf:",
        """return {seconds,summary,
    recovered:result.rows.flatMap((r,i)=>r.recovered==null?[]:[[r.c,i+2,r.recovered]]),
    otf:""",
    )
    result = page.evaluate(method, [data, {"strokes": DESIGNS[choice]}, None])
    info = check(b64decode(result["otf"]), result, file)
    face = Face(file)
    printout = np.stack([face.draw(c) for c in QUERY])
    scores = dict(**compare(printout, target), **optical(printout, target))
    assert info["glyphs"] == 374 and info["error"] < 1e-6
    return dict(
        sha=info["sha"],
        size=info["bytes"],
        glyphs=info["glyphs"],
        iou=scores["iou"].tolist(),
        metrics={k: float(v.mean()) for k, v in scores.items()},
        full=[len(unbounded(file, result["slots"], s)) for s in [128, 96, 64]],
        seconds=result["seconds"],
        recovered=result["recovered"],
        coordinates=info["coords"],
        error=info["error"],
        substitutions=info["substitutions"],
    )


def cases(root, batch):
    if batch in ("outside", "reserve"):
        for i, entry in enumerate(trial(root)):
            if (i % 2) == int(batch == "reserve"):
                yield entry
    else:
        for entry in panels(root, batch == "fresh"):
            if batch == "fresh" or (entry[0] == "extra") == (batch == "extra"):
                yield entry


def original(root, chrome):
    folder = root / OUT
    out = folder / "outside-before"
    out.mkdir(exist_ok=True)
    results = {}
    with browser(chrome) as b:
        tab = b.new_page()
        tab.context.set_offline(True)
        errors = connect(tab, folder / "mixture.html")
        for _, name, observed, _ in trial(root):
            encoded = b64encode(observed.tobytes()).decode()
            try:
                packet = tab.evaluate(script("kana"), [encoded, {"strokes": {}}, None])
            except Exception as e:
                if "交差します" not in str(e):
                    raise
                info = {"error-text": str(e).split("\n")[0][:120]}
            else:
                info = check(b64decode(packet["otf"]), packet, out / (name + ".otf"))
            results[name] = info
            print(name, info.get("error-text", "ok"), flush=True)
        assert not errors, errors
    write(out / "trial.json", results)


def run(root, batch, chrome, source, refresh):
    if batch == "previous":
        original(root, chrome)
        return
    folder = root / OUT
    page = source or folder / "coach.html"
    stamp = hash_of(page)
    output = folder / "adapted"
    output.mkdir(exist_ok=True)
    start = monotonic()
    with browser(chrome) as b:
        tab = b.new_page()
        tab.context.set_offline(True)
        errors = connect(tab, page)
        for part, name, observed, target in cases(root, batch):
            file = output / (name + ".json")
            if not refresh and file.exists() and read_json(file)["page"] == stamp:
                continue
            external = part in ("other", "related")
            plate = "kana" if external or part == "fresh" else "both"
            encoded = b64encode(observed.tobytes()).decode()
            doc = folder / ("outer-4" if external else "folds-4") / (name + ".json")
            verification = read_json(doc)
            assert verification["plate"] == PLATES[plate]
            assert not set(verification["plate"]) & set(QUERY)
            choices = study(tab, PLATES[plate], encoded, verification)
            base = output / (name + "-main.otf")
            main = emit(tab, base, plate, encoded, "main", target)
            if not external:
                reference = (
                    folder / ("mixture-fresh" if part == "fresh" else "mixture") / (name + ".otf")
                )
            else:
                reference = folder / "outside-before" / (name + ".otf")
            old = hash_of(reference) if reference.exists() else None
            if old:
                assert main["sha"] == old, (name, main["recovered"], "default changed")
            tag = choices["tag"]
            fitted = (
                main
                if tag == "main"
                else emit(tab, output / (name + "-fit.otf"), plate, encoded, tag, target)
            )
            assert not errors, errors
            design = dict(
                source=hash_of(doc),
                page=stamp,
                part=part,
                name=name,
                old=old,
                policy=choices,
                original=main,
                candidate=fitted,
            )
            write(file, design)
            print(
                name,
                round(monotonic() - start, 1),
                tag,
                main["recovered"],
                round(main["metrics"]["iou"], 5),
                round(fitted["metrics"]["iou"], 5),
                flush=True,
            )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--batch",
        choices=["outside", "reserve", "base", "fresh", "extra", "previous"],
        default="base",
    )
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--source", type=Path)
    p.add_argument("--refresh", action="store_true")
    run(**vars(p.parse_args()))

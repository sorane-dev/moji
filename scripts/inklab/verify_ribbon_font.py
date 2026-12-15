"""Generate and re-read a complete OpenType font in the real browser engine."""

from argparse import ArgumentParser
from base64 import b64encode, b64decode
from pathlib import Path
from time import monotonic

import numpy as np

from kana_data import names, positions, read, index, QUERY
from metrics import compare, optical, topology
from proof_bench import uncut
from panel_context import PLATES, write
from print_data import Face
from proof_bank import fresh_files
from ribbon_pack import OUT
from sources import ROOT, hash_of
from syllable_proof import PROOF, check
from verify_field import browser
from verify_syllables import connect


def script(plate, press=None):
    src = PROOF.replace(
        "const letters=packed.samples.both;", "const letters=packed.samples." + plate + ";"
    )
    src = src.replace(
        "const hand=prepareHand", "const start=performance.now(); const hand=prepareHand"
    )
    src = src.replace(
        "const edition=generatePage",
        "if(settings.strokes)settings.strokes={...rDesign(),...settings.strokes};const edition=generatePage",
    )
    src = src.replace(
        "const face=new FontFace",
        """const seconds=(performance.now()-start)/1000;
    const summary=result.rows.map(row=>{
        if(!row.analysis)return null;
        const {requests,status}=row.analysis;
        return [row.c,row.k,status.level,+status.cut,+status.warning,
                requests.map(t=>[t.id,+t.flat,t.trust,t.vote])];
    }).filter(Boolean);
    const face=new FontFace""",
    )
    if press:
        src = src.replace(
            "const result=await edition.font();",
            """
 const table=await edition.complete();
 const {instance}=await WebAssembly.instantiate(await unpack64(pressKit.code),{});
 const tools=pressTools(instance.exports);
 const plan='PLAN';
 const rows=table.rows.map(row=>row.b&&!["\\u3099","\\u309a"].includes(row.c)?tools.refine(row,plan).out:row);
 const result={...table,rows,...proofFont(packed.font,rows,table.imports,packed.authors)};
""".replace("PLAN", press),
        )
    return src.replace("return {otf:", "return {seconds,summary,otf:")


def panels(root, fresh):
    if fresh:
        for code, file in fresh_files(root).items():
            face = Face(file)

            def plate(chars, face=face):
                return np.stack([face.draw(c) for c in chars])

            yield "fresh", code, plate(PLATES["kana"]), plate(QUERY)
    else:
        images = read(root)
        for split in ("val", "test", "final", "extra"):
            for i in positions(split):
                yield split, names()[i], images[i, index(PLATES["both"])], images[i, index(QUERY)]


def unbounded(file, slots, size):
    face = Face(file, size)
    bad = []
    for gid, (c, r, b) in enumerate(slots, 2):
        if b is None or c in ("　", "\u3099", "\u309a"):
            continue
        face.draw_gid(gid)
        a, h = topology(uncut(face) >= 128)
        if (a, h) != (b, len(r) - b):
            bad.append([c, gid, b, len(r) - b, a, h])
    return bad


def run(root, source, reader, chrome, fresh, limit, variant, press):
    folder = root / OUT
    if not source:
        source = folder / (reader + ".html")
    output = folder / (
        reader
        + ("-fresh" if fresh else "")
        + ("-" + variant if variant else "")
        + ("-" + press if press else "")
    )
    output.mkdir(exist_ok=True, parents=True)
    method = script("kana" if fresh else "both", press)
    setup = {"strokes": {}} if variant != "old" else {}
    start = monotonic()
    specs = {}
    with browser(chrome) as b:
        context = b.new_context()
        context.set_offline(True)
        page = context.new_page()
        errors = connect(page, source)
        for j, (part, name, plate, target) in enumerate(panels(root, fresh)):
            if limit and j >= limit:
                break
            data = b64encode(plate.tobytes()).decode()
            result = page.evaluate(method, [data, setup, None])
            file = output / (name + ".otf")
            info = check(b64decode(result["otf"]), result, file)
            info["full"] = {str(s): unbounded(file, result["slots"], s) for s in [128, 96, 64]}
            face = Face(file)
            printed = np.stack([face.draw(c) for c in QUERY])
            scores = dict(**compare(printed, target), **optical(printed, target))
            raw = {k: v.tolist() for k, v in scores.items()}
            stats = {k: float(np.mean(v)) for k, v in scores.items()}
            specs[name] = dict(
                part=part,
                summary=result["summary"],
                seconds=result["seconds"],
                info=info,
                metrics=stats,
                glyphs=raw,
            )
            pts = output / (name + ".npy")
            np.save(pts, np.frombuffer(b64decode(result["points"]), "<f8"))
            print(
                name,
                round(monotonic() - start, 2),
                round(result["seconds"], 3),
                round(stats["iou"], 5),
                len(info["raster"]),
                sum(s[3] for s in result["summary"]),
                flush=True,
            )
            assert not errors, errors
        context.close()
    write(
        output / "proof.json",
        dict(letters=QUERY, reader=reader, html=hash_of(source), variant=variant, cases=specs),
    )
    for tag in dict.fromkeys(r["part"] for r in specs.values()):
        items = [v for v in specs.values() if v["part"] == tag]
        print(
            tag,
            len(items),
            round(float(np.mean([v["metrics"]["iou"] for v in items])), 6),
            sum(len(v["info"]["raster"]) for v in items),
            round(float(np.median([v["seconds"] for v in items])), 3),
            flush=True,
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path)
    p.add_argument("--reader", default="mixture")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--variant", default="")
    p.add_argument("--press", choices=["display", "book", "fine"])
    run(**vars(p.parse_args()))

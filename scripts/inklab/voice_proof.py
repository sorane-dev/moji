"""Held-out voicing and small-kana checks on the actual browser inference code."""

import argparse
from base64 import b64encode, b64decode
from pathlib import Path
from tempfile import TemporaryDirectory
import unicodedata as ud

import cv2
import numpy as np

from kana_data import PANEL, read, positions, index, files
from kana_master import paths
from kana_rules import groups
from marks_data import VOICED
from metrics import compare, interval, topology
from panel_context import PLATES, write
from print_data import Face
from sources import ROOT, hash_of
from syllables import FOLDER
from verify_syllables import connect
from verify_field import browser
from elastic_curves import polygon, render

METHODS = ["paste", "average", "match"]

BUILD = """
([letters,raw,modes])=>{
 const obs=Object.fromEntries(partition(Uint8Array.from(atob(raw),c=>c.charCodeAt(0)),16384).map((v,j)=>[letters[j],v]));
 const plan=studio.study(obs),p=studio.rank(plan,"separate"),lib=studio.tips.collect(obs);
 const printed={},points=[],parts=[],events=[];
 function base(c){
   if(printed[c])return printed[c];
   const k=p[c].indexOf(Math.max(...p[c]));
   const row=studio.make(plan,c,k);
   return printed[c]=packed.kana.includes(c)?studio.tips.apply(row,lib):row;
 }
 function collect(row,split){
   points.push(...row.x);
   parts.push([row.r,row.b,split]);
 }
 for(const c of packed.voiced){
   const {base:stem,piece}=studio.parts.recipe(c);
   const body=base(stem),sign=base(piece);
   collect({...unitePaths([body.x,sign.x]),r:body.r.concat(sign.r),b:body.b+sign.b},sign.r.length);
   for(const mode of modes){
      const row=studio.parts.voice(c,body,sign,plan,mode);
      collect(row,sign.r.length);
      if(row.mark.white<1.6)events.push([c,mode,row.mark.white]);
   }
 }
 const a=new Uint8Array(Float32Array.from(points).buffer);
 let out="";
 for(let j=0;j<a.length;j+=8192)out+=String.fromCharCode(...a.subarray(j,j+8192));
 return {out:btoa(out),parts,events};
}
"""


def stats(x):
    return {k: float(np.mean(v)) for k, v in x.items()}


def average(rows):
    return {k: np.array([v[k] for v in rows]) for k in rows[0]}


def score(output, target, valid):
    x, r, bands = output
    y = compare(x[valid], target[valid])
    # Evaluate the local region without changing global coordinates.
    y["corner_iou"] = compare(x[valid, :52, 76:], target[valid, :52, 76:])["iou"]
    y["collapse"] = np.array([topology(q >= 128)[0] for q in x[valid]]) < r[valid]
    y["touch"] = np.array([a for a in bands])[valid]
    return stats(y)


def view(table):
    arr = []
    counts = []
    touch = []
    for x, r, b, n in table:
        glyph = paths(x, r)

        def print_ink(curves):
            return render(*polygon(curves)[:3])

        im = print_ink(glyph)
        a = print_ink(glyph[:-n]) >= 128
        mark = print_ink(glyph[-n:]) >= 128
        touch.append(bool((cv2.dilate(a, np.ones((3, 3), np.uint8)) & mark).any()))
        counts.append(b)
        arr.append(im)
    return np.stack(arr), np.array(counts), touch


def study(page, root, split):
    letters = PLATES["both"]
    faces = PANEL[split]
    src = files(root)
    rows = {name: [] for name in ["fixed", *METHODS]}
    gaps = []
    total = 0
    query = np.array([ud.normalize("NFD", c)[0] not in letters for c in VOICED])
    for number, name in enumerate(faces):
        x = read(root)[positions(split)[number], index(letters)]
        out = page.evaluate(BUILD, [letters, b64encode(x.tobytes()).decode(), METHODS])
        pts = np.frombuffer(b64decode(out["out"]), "<f4").reshape(-1, 3, 2).astype(float)
        idx = 0
        glyphs = []
        for r, b, n in out["parts"]:
            stop = idx + sum(r)
            glyphs.append((pts[idx:stop], r, b, n))
            idx = stop
        assert idx == len(pts)
        face = Face(src[name])
        targets = [face.draw(c) for c in VOICED]
        valid = np.array([q is not None for q in targets]) & query
        total += int(valid.sum())
        target = np.stack([q if q is not None else np.zeros((128, 128), np.uint8) for q in targets])
        progress = [name, int(valid.sum())]
        for j, key in enumerate(rows):
            rec = score(view(glyphs[j :: len(rows)]), target, valid)
            rows[key].append(rec)
            if rec["touch"] and key != "fixed":
                print("CONTACT", key, name, rec["touch"], flush=True)
            progress.append(
                [key, round(rec["iou"], 4), round(rec["corner_iou"], 4), round(rec["touch"], 4)]
            )
        print(*progress, flush=True)
        gaps.extend([[name, *r] for r in out["events"]])
    group = groups(faces)
    result = {}
    for key, data in rows.items():
        series = average([stats(average([data[i] for i in members])) for members in group])
        result[key] = dict(
            faces=data, series={k: v.tolist() for k, v in series.items()}, mean=stats(series)
        )
    tests = {}
    for k in ["fixed", "paste", "average"]:
        tests[k] = {}
        for prop in ["iou", "corner_iou", "touch", "area_pp", "combined"]:
            diff = np.array(result["match"]["series"][prop]) - result[k]["series"][prop]
            tests[k][prop] = dict(gain=float(diff.mean()), ci=interval(diff))
    print(split, total, len(group), tests, flush=True)
    return dict(
        names=faces,
        hand=letters,
        targets="".join(np.array(list(VOICED))[query]),
        n=total,
        groups=[list(map(int, g)) for g in group],
        metrics=result,
        tests=tests,
        gaps=gaps,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--page", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--split", nargs="+", choices=["test", "val", "final"], default=["val"])
    a = p.parse_args()
    with TemporaryDirectory() as tmp, browser(a.chrome) as b:
        path = Path(tmp) / "study.html"
        path.write_bytes(a.page.read_bytes())
        q = b.new_page()
        errors = connect(q, path)
        for split in a.split:
            report = study(q, a.root, split)
            assert not errors, errors
            write(
                a.root / FOLDER / ("voice-" + split + ".json"), dict(page=hash_of(path), **report)
            )

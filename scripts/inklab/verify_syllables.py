"""Compare local Wasm and JavaScript with the training-side inference."""

from argparse import ArgumentParser
from base64 import b64decode
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from air_book import Layout
from kana_data import positions, index, read, QUERY
from kana_fit import KANA, cubic
from cap_revise import Splice
from cap_infer import Artist, examples
from panel_context import PLATES, write
from sources import ROOT, hash_of
from syllables import FOLDER
from verify_field import browser


RUN = """
([i,letters,method,chars])=>{
 const plan=studio.study(studio.preset(i,letters)),rank=studio.rank(plan,method);
 const choices=[],goals=[],ratios=[],points=[],fail=[],n=[],codes=[],damped=[];
 for(const c of chars){
   const choice=rank[c],k=choice.indexOf(Math.max(...choice));
   choices.push(...choice);
   goals.push(...plan.goal[c]);ratios.push(plan.ratio[c]);
   const result=studio.make(plan,c,k,{smooth:false});
   if(!result.clean||result.clipped)fail.push(c);
   codes.push(...result.code);
   damped.push(result.damping);
   n.push(result.x.length);
   points.push(...result.x);
 }
 const raw=new Uint8Array(Float32Array.from(points).buffer);
 let out="";
 for(let m=0;m<raw.length;m+=8192)out+=String.fromCharCode(...raw.subarray(m,m+8192));
 return {choices,goals,ratios,weight:[...plan.morph],prior:[...plan.old],
   counters:plan.white,codes,n,damped,fail,out:btoa(out)};
}
"""


def connect(page, path):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(path.resolve().as_uri())
    page.locator("body#ready").wait_for(state="attached", timeout=15000)
    assert not errors, errors
    return errors


def compare(page, root, all_sets):
    a = Layout(root)
    plates = read(root)[positions("test")[:4]]
    gaps = {
        k: []
        for k in ["goals", "ratios", "weight", "prior", "counters", "choices", "codes", "points"]
    }
    changed = []
    flags = []
    same = 0
    total = 0
    for idx, name in enumerate(PLATES):
        letters = PLATES[name]
        for i in range(4) if all_sets else [idx]:
            g, b, w = a.plan(letters, plates[i, index(letters)])
            method = ["morph", "separate", "openings", "separate"][idx]
            rule = dict(openings="soft", separate="rooms", morph="lakes")[method]
            chars = KANA if name == "both" else QUERY
            n = [KANA.index(c) for c in chars]
            result = page.evaluate(RUN, [i, letters, method, chars])
            rank = a.rank(w, method)
            ref = dict(
                goals=g[n].ravel(),
                ratios=b[n],
                weight=w["morph"],
                prior=w["old"],
                counters=[w["counter"]["joint"][c] for c in result["counters"]],
                choices=np.concatenate([rank[c] for c in chars]),
            )
            result["counters"] = list(result["counters"].values())
            for key, row in ref.items():
                gaps[key].extend(abs(np.array(row) - result[key]))
            pts = np.frombuffer(b64decode(result["out"]), "<f4")
            worst = 0
            m = j = u = 0
            flags.extend([[name, i, c] for c in result["fail"]])
            for c, h, count, damp in zip(chars, n, result["n"], result["damped"], strict=True):
                total += 1
                length = len(rank[c])
                k = np.argmax(result["choices"][m : m + length])
                m += length
                if k == np.argmax(rank[c]):
                    same += 1
                outline, info = a.fit(c, g[h], b[h], w, rule, int(k))
                x = cubic(outline)[0].ravel()
                code = np.array(info["code"])
                gaps["codes"].extend(abs(code - result["codes"][u : u + len(code)]))
                u += len(code)
                e = abs(x - pts[j : j + count])
                if max(e) > 0.025 or info["damping"] != damp:
                    changed.append([name, i, c, float(max(e)), info["damping"], damp])
                gaps["points"].extend(e)
                worst = max(worst, max(e))
                j += count
            assert j == len(pts) and u == len(result["codes"])
            print(name, i, same, total, "max", worst, "flags", result["fail"], flush=True)
    stats = {
        k: dict(mean=float(np.mean(x)), p99=float(np.percentile(x, 99)), maximum=float(max(x)))
        for k, x in gaps.items()
    }
    print(stats, changed[:15], flush=True)
    return dict(n=total, same=same, errors=stats, changed=changed, flags=flags)


def compare_pens(page, root, all_sets):
    a = Layout(root)
    artists = {kind: Artist(root, kind) for kind in ("plain", "synth")}
    letters = PLATES["both"]
    plates = read(root)[positions("test")[:4]][:, index(letters)]
    total = hits = count = 0
    mismatch = []
    errors = {k: [] for k in ["curves", "attention", "coords"]}
    for i in range(4) if all_sets else [2]:
        g, b, w = a.plan(letters, plates[i])
        labels, bank = examples(letters, plates[i])
        check = page.evaluate(
            """i=>{
          window.pens=studio.tips.collect(studio.preset(i));
          return pens.bank.map(t=>t.c).join("")
        }""",
            i,
        )
        assert check == "".join(labels)
        for c in KANA if all_sets else QUERY:
            j = KANA.index(c)
            path, note = a.fit(c, g[j], b[j], w, "separate")
            q = Splice(c, path)
            if not len(q.slices):
                continue
            m = np.array([labels]) != c
            for kind, artist in artists.items():
                v, p = artist.predict(q.keys, bank, np.broadcast_to(m, (len(q.keys), len(bank))))
                shape, active, _ = q.apply(v, range(len(q.keys)), 1.0, *note["topology"], a.press)
                x, r = cubic(shape)
                # Identical preliminary cubics isolate the pen model
                # from roundoff around candidate and contact decisions.
                actual = page.evaluate(
                    """([c,kind,r,x,b])=>{
                   const row={c,r,x:Float64Array.from(x),b};
                   const out=studio.tips.apply(row,pens,kind);
                   return {used:out.used,r:out.r,x:[...out.x],
                      v:out.tips.map(t=>[...t.shape]),p:out.tips.map(t=>[...t.w])}
                }""",
                    [c, kind, [len(h) for h in q.rings], q.x.ravel().tolist(), note["topology"][0]],
                )
                total += 1
                count += len(q.keys)
                errors["curves"].extend(abs(v - actual["v"]).ravel())
                errors["attention"].extend(abs(p - actual["p"]).ravel())
                if r != actual["r"] or active != actual["used"]:
                    mismatch.append([c, i, kind, r, actual["r"], active, actual["used"]])
                    continue
                hits += len(active)
                errors["coords"].extend(abs(x.ravel() - actual["x"]))
        print("pen", i, count, hits, len(mismatch), flush=True)
    stats = {
        k: dict(mean=float(np.mean(x)), p99=float(np.percentile(x, 99)), maximum=float(max(x)))
        for k, x in errors.items()
    }
    print(stats, mismatch[:5], flush=True)
    assert not mismatch and max(v["maximum"] for v in stats.values()) < 1.0e-5
    return dict(tested=total, endings=count, accepted=hits, errors=stats, disagreement=mismatch)


def validate(info):
    assert info["same"] == info["n"] and not info["flags"]
    for name in ("goals", "ratios", "weight", "prior", "counters", "choices", "codes"):
        assert info["errors"][name]["maximum"] < 5e-5
    assert info["errors"]["points"]["p99"] < 0.004
    assert info["errors"]["points"]["maximum"] < 0.080


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--page", type=Path, default=ROOT / FOLDER / "syllables.html")
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--pens-only", action="store_true")
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    with TemporaryDirectory() as tmp, browser(a.chrome) as b:
        path = Path(tmp) / "index.html"
        path.write_bytes(a.page.read_bytes())
        page = b.new_page()
        errors = connect(page, path)
        info = {}
        if not a.pens_only:
            info = compare(page, a.root, a.all)
            validate(info)
        info["tips"] = compare_pens(page, a.root, a.all)
        assert not errors, errors
        if a.all and not a.pens_only:
            write(a.root / FOLDER / "browser.json", dict(page=hash_of(path), **info))

"""Can the reference sheet judge the gain from changing a new character?"""

from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path
from time import monotonic

import numpy as np

from kana_data import QUERY
from panel_context import PLATES, write
from ribbon_pack import OUT
from ribbon_external import trial, evaluate
from sources import hash_of, ROOT
from verify_field import browser
from verify_ribbon_font import panels
from verify_syllables import connect

DESIGNS = {
    "draft": {"on": False},
    "main": {},
    "soft": {"axis": 0.45, "brush": 0.45, "layout": 0.45, "straight": False},
    "brush": {"axis": 0, "brush": 1, "layout": 0, "release": False},
    "motion": {"axis": 1, "brush": 0, "layout": 0, "release": False},
    "layout": {"axis": 0, "brush": 0, "layout": 1, "release": False},
    "still": {"axis": 1, "brush": 1, "layout": 0},
    "half": {"axis": 1, "brush": 1, "layout": 0.5},
    "push": {"axis": 1, "brush": 1, "layout": 1.4},
    "gentle": {"axis": 0.62, "brush": 0.7, "layout": 0.65},
    "adjust": {"axis": 0.6, "brush": 0.5, "layout": 1.2, "straight": False},
}
EVAL = """
([letters,bytes,query,theory,plans,count])=>{
 const intakes=Object.fromEntries(partition(Uint8Array.from(atob(bytes),c=>c.charCodeAt(0)),16384).map((x,j)=>[letters[j],x]));
 const holdouts=Object.fromEntries(partition(Uint8Array.from(atob(theory),c=>c.charCodeAt(0)),16384).map((x,j)=>[query[j],x]));
 const kana=Array.from(letters).filter(c=>packed.kana.includes(c));
 function render(samples,hidden,answers){
   const hand=prepareHand(packed,studio,samples);
   const edition=generatePage(packed,studio,hand,{strokes:rDesign()});
   const config=plans.map(p=>({...rDesign(),...p}));
   return Array.from(hidden,c=>{
     if(Object.hasOwn(samples,c))throw Error("Reference exposed");
     let result;
     try{result=edition.get(c)}catch(e){
       if(!String(e.message).includes("交差"))throw e;
       return {c,failed:true};
     }
     const {before,requests,tip}=result.analysis;
     const refs=requests.map(m=>[m.id,+m.flat,m.trust,m.vote,m.square,m.old,m.guess,m.desired]);
     const candidates=config.map((setting,i)=>i===0?before:i===1?result:penMotion.writer.write(before,requests,tip,setting).row);
     // The answer is consulted only after all outlines have been generated.
     const y=answers[c];
     const measured=studio.read(c,y);
     const scores=candidates.map(r=>{
       const {traits,ink}=shapeMask(studio.ops,r);
       let common=0,total=0,same=0,area=0,l2=0;
       for(let j=0;j<y.length;j++){
         const a=ink[j],b=y[j]/255;
         common+=+(a>=.5&&b>=.5);total+=+(a>=.5||b>=.5);
         same+=Math.min(a,b);area+=Math.max(a,b);l2+=(a-b)**2;
       }
       return [common/Math.max(1,total),same/Math.max(1,area),l2/16384,...traits.slice(0,6)];
     });
     return {c,k:result.k,scores,refs,goal:Array.from(measured.p.slice(0,6)),shape:measured.shape};
   });
 }
 const validate=[];
 for(let k=0;k<count;k++){
   const hidden=kana.filter((c,j)=>j%count===k);
   if(!hidden.length)continue;
   const given=Object.fromEntries(Object.entries(intakes).filter(([c,x])=>!hidden.includes(c)));
   if(!Object.keys(given).length)continue;
   validate.push(...render(given,hidden,intakes));
 }
 return [validate,render(intakes,query,holdouts)];
}
"""


def run(root, source, folds, chrome, limit, external):
    folder = root / OUT
    html = source or folder / "mixture.html"
    directory = folder / (("outer-" if external else "folds-") + str(folds))
    directory.mkdir(exist_ok=True)
    start = monotonic()

    def blob(mask):
        return b64encode(mask.tobytes()).decode()

    with browser(chrome) as b:
        q = b.new_page()
        q.context.set_offline(True)
        errors = connect(q, html)
        total = 0
        for fresh in (True,) if external else (True, False):
            letters = PLATES["kana" if fresh else "both"]
            for part, name, samples, truth in trial(root) if external else panels(root, fresh):
                if limit and total >= limit:
                    return
                total += 1
                if set(QUERY) & set(letters):
                    raise ValueError("query overlaps references")
                res, hidden = q.evaluate(
                    EVAL,
                    [letters, blob(samples), QUERY, blob(truth), list(DESIGNS.values()), folds],
                )
                assert not errors, errors
                assert set(p["c"] for p in res) == set(PLATES["kana"])
                entry = dict(
                    page=hash_of(html),
                    part=part,
                    face=name,
                    plate=letters,
                    folds=folds,
                    options=DESIGNS,
                    support=res,
                    test=hidden,
                )
                write(directory / (name + ".json"), entry)
                inner, outer = (
                    np.array([e["scores"] for e in v if "scores" in e]).mean(0)[:, 1]
                    for v in (res, hidden)
                )
                winner = evaluate(res)["chosen"]
                print(
                    name,
                    round(monotonic() - start, 2),
                    winner,
                    np.round(
                        [inner[1] - inner[0], outer[1] - outer[0], outer[winner] - outer[1]], 4
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--source", type=Path)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    p.add_argument("--folds", type=int, default=4)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--external", action="store_true")
    run(**vars(p.parse_args()))

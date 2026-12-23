"""High-resolution master from thirteen acquired PNGs with no unknown-size teacher."""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import torch
from comparison import read
from continuum_data import EXTERNAL
from cross_size import more_sizes
from dense_study import DENSE
from endpoint_fit import refine
from highres import ACGJM
from joint_fit import solver
from master_fit import OPTIONS,STEPS,tighten
from metrics import save_json
from native_study import analyze
from panel_input import RETRY_LIMIT
from panel_tighten import GROUP,parent
from panels_data import collection
from panels_fit import SIZES,fit
from panels_retry import revise
from preflight import fix,pack
from prepare import digest
from scale_data import teach
from web_finish import STEPS as RESOLUTION,marks

LABEL="detail13"
METHOD="sharp"


def plan(root,*,create=False):
    file=root/LABEL/"selection.json"
    cfg={"seed":digest(root/"peer-image/selection.json"),"winner":LABEL,"grid":DENSE,
         "fit":METHOD,"options":json.loads(json.dumps(OPTIONS[METHOD])),
         "steps":STEPS,"control":RESOLUTION,"limit":RETRY_LIMIT,"inputs":list(SIZES),
         "solver":digest(solver())}
    if create and not file.exists():
        file.parent.mkdir(exist_ok=True)
        save_json(file,cfg)
    if read(file)!=cfg:
        raise ValueError("changed master parameters")
    return digest(file)


def clean(root,candidate,partial,obs,*,directory=None):
    from solid_fit import fit as repair, recover, summary, allowed
    from preflight import improve, shapes, NoDisplayRepair, flat_runs, certify
    from endpoint_fit import clear
    from canvas_fit import raw_font
    from hashlib import sha256
    def fallback(path,samples,sizes,donors):
        alternatives=[(name+"-level",p) for name,base in donors for p,_ in shapes(base)]
        flat=list(flat_runs(path))
        try:
            return improve(path,samples,sizes,alternatives+flat)
        except NoDisplayRepair:
            before=summary(path,samples)
            valid=[]
            for name,p in flat:
                after=summary(p,samples)
                if allowed(before,after) and clear(p):
                    valid.append((before["native"]-after["native"],name,p))
            for loss,name,p in sorted(valid):
                if certify(p):
                    return p,{"sizes":list(sizes),"change":{"source":name},"loss":loss}
            p,info=recover(root,path,samples,donors[0][1])
            return p,{"sizes":list(sizes),"change":{"source":"refit"},"recovery":info}
    calibrated,zoom=fix(candidate,obs,(("partial",partial),),fallback=fallback,
        dest=directory/"screen" if directory else None,
        identity=sha256(raw_font(candidate)).hexdigest() if directory else None)
    solid,corrections=repair(root,calibrated,obs)
    paths=solid["paths"].copy()
    contacts={}
    for i in marks(solid):
        for focus in (True,False):
            try:
                rec=refine(paths[i],SIZES,steps=RESOLUTION,focus=focus)
                break
            except ValueError:
                if not focus:
                    raise
        paths[i]=rec["path"]
        contacts[i]=rec["kind"]
    return pack(paths),{"zoom":zoom,"geometry":corrections,"contacts":contacts}


def infer(root,obs,*,vertices=False):
    from peer_request import process
    token=plan(root)
    if vertices:
        from vertex_master import plan as verify, restore
        verify(root,token)
    threads=torch.get_num_threads()
    try:
        torch.set_num_threads(1)
        initial,_,_,_=process(root,obs[512])
        measured=[{s:obs[s][i] for s in SIZES} for i in range(len(obs[512]))]
        partial,codes=fit(initial,measured)
        middle,_,_=revise(initial,partial,codes,measured,limit=RETRY_LIMIT)
        refined,steps=tighten(middle,obs,METHOD)
        if vertices:
            refined,events=restore(root,refined,obs)
        final,adjustments=clean(root,refined,middle,obs)
        if vertices:
            adjustments["vertices"]=events
        return final,moves(steps,adjustments)
    finally:
        torch.set_num_threads(threads)


def moves(steps,changes):
    group={int(k) for events in changes.values() for k in events}
    return [33025 if i in group else 33000+int(v) if v else 0 for i,v in enumerate(steps)]


def run(root,part,*,vertices=False):
    teacher,order=collection(root,part)
    partial,_,base=parent(root,part,order)
    obs={s:teach(teacher,s) for s in SIZES}
    token=plan(root,create=True)
    trial=root/GROUP/part/f"{METHOD}-{STEPS}"
    doc=read(trial/"chosen.json")
    file=trial/"paths.json.gz"
    cfg=doc["config"]
    if (doc["vectors"]!=digest(file) or cfg["base"]!=base or cfg["mode"]!=METHOD
        or cfg["steps"]!=STEPS or cfg["option"]!=read(root/LABEL/"selection.json")["options"]
        or cfg["order"]!=order or cfg["solver"]!=digest(solver())):
        raise ValueError("invalid tight master")
    label=LABEL
    parent_token=digest(trial/"chosen.json")
    if vertices:
        import vertex_master
        label=vertex_master.LABEL
        token=vertex_master.plan(root,token,create=True)
        file,parent_token,events=vertex_master.locate(root,part,order,file)
    folder=root/label/part
    folder.mkdir(exist_ok=True)
    path=folder/"repaired.json.gz"
    journal=folder/"repaired.json"
    config={"parent":parent_token,"method":token,"order":order}
    if not journal.exists():
        with gzip.open(file,"rt") as f:
            candidate=json.load(f)
        result,changes=clean(root,candidate,partial,obs,directory=folder)
        if vertices:
            changes["vertices"]=events
        with gzip.open(path,"wt") as f:
            json.dump(result,f)
        save_json(journal,{"config":config,"changes":changes,"paths":digest(path)})
    report=read(journal)
    if report["config"]!=config or report["paths"]!=digest(path):
        raise ValueError("changed postprocess")
    with gzip.open(path,"rt") as f:
        result=json.load(f)
    print("repaired",part,{k:len(v) for k,v in report["changes"].items()},flush=True)
    edit=moves(doc["codes"],report["changes"])
    if part=="gj":
        rows=read(root/"gj/manifest.json")["rows"]
        summary=analyze(folder,label,ACGJM,rows,teacher,order,obs,result,
                    {"correction":edit,"repairs":digest(journal)},token,grid=DENSE)
        if (summary["display_failures"] or
            not set(summary["acquisition_misses"])<=set(read(root/"solid13/gj/solid13-summary.json")["acquisition_misses"])):
            raise ValueError("unexpected regression")
        other=more_sizes(teacher,folder/f"{label}.otf",teacher.ids,EXTERNAL)
        save_json(folder/f"{label}-external.json",other)
        print("external",other["passed"],flush=True)
    else:
        from panel_tighten import scoring
        summary=scoring(result,teacher,folder,order,obs,parent(root,part,order)[1])
        save_json(folder/"audit.json",{"summary":summary,"record":digest(journal),"font":digest(folder/"local.otf")})
        print(part,summary,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("part",choices=("validation","independent","gj"))
    p.add_argument("--vertices",action="store_true")
    a=p.parse_args()
    torch.set_num_threads(1)
    run(a.root,a.part,vertices=a.vertices)

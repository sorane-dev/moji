"""Frozen small-grid inference from an aligned 512 px glyph.

GPU weights are learned on MJ training characters. Evaluate candidate epochs
with a numerical readout (flex) on the same input-only query layout as the
production CLI. Never include a glyph identifier, a reference or its mask.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile
from time import monotonic

import numpy as np
from comparison import read
from metrics import save_json
from micro_data import crops,exact,SMALL,WIDTH
from peer_errors import GROUP as CACHE
from prepare import ROOT,digest

BINARY=ROOT/"target/release/examples/glyph_exposure"
GROUP="exposure"
EPOCHS=18
CHECKS=(1,3,6,10,14,17,18)
BATCH=768


def training(root,s,stage):
    if stage=="dense":
        return root/"micro"/str(s)/"train/index.json"
    if stage=="phase":
        return root/"phase/161"/str(s)/"manifest.json"
    raise ValueError("unknown exposure stage")


def checkpoint(root,s,e,stage="dense"):
    if s not in SMALL or not 1<=e<=EPOCHS:
        raise ValueError("invalid checkpoint request")
    folder=root/GROUP/f"{s}-{stage}"
    log=read(folder/"training.json")
    data=read(training(root,s,stage))
    n=data["sites" if stage=="dense" else "count"]
    seed=833700 if stage=="dense" else 834700
    if stage=="phase":
        base=checkpoint(root,s,18,"dense").resolve()
        if any(Path(v["initial"]).resolve()!=base for v in log[:e]):
            raise ValueError("mismatched initial weights")
    if len(log)<e or any((r["grid"],r["epoch"],r["population"],r["sites"],r["device"],r["batch"],r["seed"])!=
        (s,k+1,n,589824,"wgpu",BATCH,seed+s) for k,r in enumerate(log[:e])):
        raise ValueError("incorrect training run")
    return folder/f"epoch-{e:03}.bpk"


def infer(tiles,pos,s,file,device="flex"):
    if (tiles.ndim!=3 or tiles.shape[1:]!=(WIDTH[s],WIDTH[s]) or tiles.dtype!=np.uint8 or
        pos.shape!=(len(tiles),2) or (pos<0).any() or (pos>=s).any()):
        raise ValueError("unexpected crop")
    if not len(tiles):
        return np.empty((0,3),dtype=np.float32)
    area=exact(tiles,pos,s)
    fields=np.column_stack((pos,area,np.zeros((len(tiles),2)))).astype("<f4")
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        tiles.tofile(d/"patch")
        fields.tofile(d/"queries")
        subprocess.run([BINARY,"--device",device,"--size",str(s),"--batch",str(BATCH),
            "--input",d/"patch","--queries",d/"queries","--initial",file,"--out",d/"output"],check=True)
        y=np.fromfile(d/"output","<f4").reshape(len(pos),3)
    if not np.isfinite(y).all():
        raise ValueError("bad exposure prediction")
    return y


def predict(raw,idx,s,model):
    tiles,pos=crops(raw,idx,s)
    return infer(tiles,pos,s,model)


def score(y,x,z):
    truth=y[:,0].astype(float)-127.5
    focus=y[:,2]>0
    views={"prior":x[:,4],"estimated":z[:,1],"decision":z[:,2]}
    for w in (.15,.25,.4,.65,1.):
        views[str(w)]=x[:,4]*(1-w)+.5*w*(z[:,1]+z[:,2])
    result={}
    for label,value in views.items():
        wrong=(value>=0)!=(truth>0)
        cross=np.logaddexp(0.,-value*np.sign(truth))
        result[label]=[int(wrong.sum()),int(wrong[focus].sum()),float(cross.mean()),float(np.mean(cross[focus]))]
    return {"sites":len(y),"critical":int(focus.sum()),"mae":float(np.mean(np.abs(z[:,0]-truth))),"views":result}


def observe(root,s,e,part,*,device="flex",stage="dense"):
    start=monotonic()
    folder=root/GROUP/("assess" if stage=="dense" else "adapted")/part
    folder.mkdir(exist_ok=True,parents=True)
    file=root/CACHE/part/f"grid{s}.npz"
    stamp=read(file.parent/"summary.json")["results"][str(s)]["source"]
    if stamp!=digest(file):
        raise ValueError("stale sites")
    model=checkpoint(root,s,e,stage)
    path=folder/f"grid{s}-{e:02}-{device}.json"
    meta={"source":stamp,"weights":digest(model),"epoch":e,"device":device,
          "input":digest(training(root,s,stage)),"binary":digest(BINARY)}
    with np.load(file,allow_pickle=False) as d:
        estimates=infer(d["tiles"],d["idx"][:,1:],s,model,device)
        stats=score(d["y"],d["x"],estimates)
    out=path.with_suffix(".npy")
    np.save(out,estimates)
    save_json(path,{"meta":meta,"result":stats,"seconds":monotonic()-start,"output":digest(out)})
    print(s,e,part,device,len(estimates),round(monotonic()-start,3),"s",
      round(stats["mae"],4),{k:v[:2] for k,v in stats["views"].items()},flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("s",type=int,choices=SMALL)
    p.add_argument("epochs",nargs="+",type=int)
    p.add_argument("--device",choices=("flex","wgpu"),default="flex")
    p.add_argument("--part",choices=("validation","fit","gj","independent"),default="validation")
    p.add_argument("--stage",choices=("dense","phase"),default="dense")
    a=p.parse_args()
    for e in a.epochs:
        observe(a.root,a.s,e,a.part,device=a.device,stage=a.stage)

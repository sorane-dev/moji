"""Local correspondence supervision from real, unhinted Noto Serif JP masters.

Only training reads target outlines. Match complete CFF contours, with no
cyclic re-ordering and no reliance on a common glyph index between masters.
The validation and test population includes *all* reserved characters,
including those whose contours do not admit such a correspondence.
"""
import argparse
from pathlib import Path
from time import monotonic
import freetype as ft
import numpy as np
from scipy.optimize import linear_sum_assignment

from comparison import read
from metrics import save_json
from outline import set_origin
from prepare import digest,render,split
from weight import master_files

FOLDER="motion"
SIDE=16
SOURCE=512
WEIGHTS=(300,500,700)
WIDTH=3*SIDE*SIDE+16
SCALES=(2.5,8.,24.)


def curves(face,gid):
    """Return (tags, point array) per contour in top-down 1000/em coordinates."""
    face.set_transform(ft.Matrix(65536,0,0,65536),ft.Vector(0,0))
    face.load_glyph(gid,ft.FT_LOAD_NO_HINTING|ft.FT_LOAD_NO_BITMAP|ft.FT_LOAD_NO_SCALE)
    g=face.glyph.outline
    xy=np.array(g.points,float)*(1000./face.units_per_EM)
    t=np.asarray(g.tags,dtype=np.uint8)&3
    if not len(xy) or not np.isin(t,(1,2)).all():
        raise ValueError("need a cubic outline")
    xy[:,1]=880-xy[:,1]
    start=0
    result=[]
    for end in g.contours:
        result.append((t[start:end+1],xy[start:end+1]))
        start=end+1
    return result


def correspond(source,target):
    """Reject changed segment structure, extreme shifts and order ambiguities."""
    cost=np.full((len(source),len(target)),1000.)
    for i,(t,a) in enumerate(source):
        for j,(u,b) in enumerate(target):
            if len(t)==len(u) and np.array_equal(t,u):
                delta=np.linalg.norm(b-a,axis=1)
                if delta.max()<100 and delta.mean()<52:
                    cost[i,j]=delta.mean()+.32*delta.max()
    order=linear_sum_assignment(cost)
    return {int(i):target[j][1] for i,j in zip(*order,strict=True) if cost[i,j]<1000}


def anchors(t,p):
    """Incident directions and coordinates for on-curve points and edge probes."""
    idx=np.flatnonzero(t==1)
    if not len(idx) or idx[0]!=0:
        raise ValueError("bad CFF start")
    k=len(p)
    length=(np.roll(idx,-1)-idx-1)%k+1
    if np.any((length!=1)&(length!=3)):
        raise ValueError("incomplete cubic")
    # Each vertex is followed by three samples along its outgoing segment.
    j=(idx[:,None]+np.arange(4))%k
    j[length==1,2:]=j[length==1,1:2]
    a,b,c,d=p[j].transpose(1,0,2)
    u=np.linspace(0,.75,4)[None,:,None]
    q=np.stack((a,b,c,d),axis=1)
    q[length==1,1:3]=a[length==1,None]+np.array([1/3,2/3])[None,:,None]*(d-a)[length==1,None]
    kernel=np.stack(((1-u)**3,3*u*(1-u)**2,3*u*u*(1-u),u**3),axis=-1).reshape(4,4)
    pos=kernel@q
    deriv=np.stack(((1-u)**2,2*u*(1-u),u**2),axis=-1).reshape(4,3)@np.diff(q,axis=1)
    inward=-deriv
    inward[:,0]=p[idx-1]-a
    outward=deriv.copy()
    outward[:,0]=b-a
    return idx,length,pos,inward,outward


def describe(contours,mates=None):
    points=[]
    guides=[]
    labels=[]
    for i,(tags,p) in enumerate(contours):
        if mates is not None and not any(i in m for m in mates):
            continue
        _,kind,pos,first,last=anchors(tags,p)
        delta=np.zeros((len(kind),4,6),np.uint8)
        if mates is not None:
            for k,m in enumerate(mates):
                if i in m:
                    d=anchors(tags,m[i])[2]-pos
                    delta[:,:,2*k:2*k+2]=np.rint(128+d).astype(np.uint8)
        v=np.stack((first,last),2)
        sizes=np.linalg.norm(v,axis=3)
        unit=(v/np.maximum(sizes[:,:,:,None],.01)).reshape(len(kind),4,4)
        here=np.zeros((len(kind),4,2))
        here[:,0,:]=np.column_stack((np.roll(kind,1),kind))==3
        here[:,1:,:]=(kind[:,None,None]==3)
        cue=np.zeros((len(kind),4,16))
        cue[:,:,:2]=pos/500.-1.
        cue[:,:,2:6]=unit
        cue[:,:,6:8]=np.clip(np.log2(sizes+1)/4-1.,-1.,1.)
        cue[:,:,8:10]=2*here-1
        cue[:,0,10]=1.
        cue[:,1:,10]=-1.
        # Repeat the two local directions to give them similar weight to context.
        cue[:,:,11:15]=unit
        cue[:,:,15]=(unit[:,:,:2]*unit[:,:,2:]).sum(2)
        points.append(pos.reshape(-1,2))
        guides.append(np.rint(127.5+127.5*cue.reshape(-1,16)).clip(0,255).astype(np.uint8))
        labels.append(delta.reshape(-1,6))
    if not points:
        return None
    return tuple(np.concatenate(z) for z in (points,guides,labels))


def features(ink,p,guide):
    """Centred coarse and fine coverage, independent of contour point count."""
    import cv2
    if ink.shape!=(SOURCE,SOURCE) or guide.shape!=(len(p),16):
        raise ValueError("wrong sampling geometry")
    outputs=[]
    half=np.arange(SIDE,dtype=np.float32)-(SIDE-1)/2.
    grid=np.stack(np.meshgrid(half,half),axis=2).reshape(1,-1,2)
    for scale in SCALES:
        width=int(round(1000/scale))
        tile=cv2.resize(ink,(width,width),interpolation=cv2.INTER_AREA)
        loc=p.astype(np.float32)[:,None,:]*(width/1000.)+grid-.5
        outputs.append(cv2.remap(tile,loc,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT))
    return np.column_stack((*outputs,guide))


def pair(faces,cp,rng):
    origin=faces[400]
    gid=origin.get_char_index(cp)
    source=curves(origin,gid)
    links=[correspond(source,curves(faces[w],faces[w].get_char_index(cp))) for w in WEIGHTS]
    data=describe(source,links)
    if not data:
        return None
    p,g,y=data
    # Balance genuine on-curve positions with samples of the stroke between them.
    use=np.flatnonzero(((g[:,10]>128)|(rng.random(len(p))<.31))&(y!=0).any(axis=1))
    set_origin(origin,SOURCE)
    x=features(render(origin,gid,SOURCE,[]),p[use],g[use])
    return x,y[use]


def run(root,limit):
    import cv2
    cv2.setNumThreads(1)
    nroot=root/"noto"
    fonts=master_files(nroot)
    source=nroot/"train/manifest.json"
    rows=read(source)["rows"][:limit]
    test={q["codepoint"] for s in ("validation","test") for q in read(nroot/s/"manifest.json")["rows"]}
    if not rows or any(split(r["radical"])!="train" or r["codepoint"] in test for r in rows):
        raise ValueError("non-training identity")
    dest=root/FOLDER/("fit-"+str(len(rows)))
    dest.mkdir(parents=True)
    faces={w:ft.Face(str(path)) for w,path in fonts.items()}
    if any(f.family_name!=b"Noto Serif CJK JP" or f.units_per_EM!=1000 for f in faces.values()):
        raise ValueError("wrong set of masters")
    seed=153421
    rng=np.random.default_rng(seed)
    n=0
    counts=np.zeros(3,np.int64)
    start=monotonic()
    offsets=[0]
    with (dest/"inputs.raw").open("xb") as x,(dest/"labels.raw").open("xb") as y:
        for i,r in enumerate(rows):
            result=pair(faces,r["codepoint"],rng)
            if result is not None:
                a,b=result
                a.tofile(x)
                b.tofile(y)
                counts+=(b[:,::2]!=0).sum(0)
                n+=len(b)
            offsets.append(n)
            if (i+1)%512==0 or i+1==len(rows):
                print(i+1,n,counts.tolist(),round(monotonic()-start,2),flush=True)
    save_json(dest/"manifest.json",dict(fonts={str(k):digest(f) for k,f in fonts.items()},
        source=digest(source),width=WIDTH,seed=seed,weights=list(WEIGHTS),
        offsets=offsets,rows=len(rows),samples=n,data=digest(dest/"inputs.raw"),labels=digest(dest/"labels.raw")))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--limit",type=int,default=16384)
    a=parser.parse_args()
    run(a.root,a.limit)

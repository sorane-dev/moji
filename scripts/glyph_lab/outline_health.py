"""Post-compile inspection of CFF or quadratic contours.

This is an intersection screen, not a proof on real numbers. Subdivide every
curve into equal parameter steps. Distinguish self-intersection, contact
between separate paths, open paths and inconsistent contour directions.
The teacher may be inspected after selection, never used by the repair code.
"""
import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path
from time import monotonic

import numpy as np
import shapely as shp
from comparison import read
from fontTools.pens.basePen import BasePen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from metrics import save_json
from prepare import digest

STEPS=32
GROUP="health"
KEYS=("open","degenerate","self","pairs","winding")


@lru_cache(None)
def basis(n,focus=False):
    if n<4:
        raise ValueError("insufficient curve samples")
    t=np.linspace(0.,1.,n+1)
    if focus:
        t=0.5*(1.-np.cos(np.pi*t))
    u=1.-t
    return np.column_stack((u**3,3*u*u*t,3*u*t*t,t**3))


class Trace(BasePen):
    def __init__(self,glyph_set=None):
        super().__init__(glyph_set)
        self.paths=[]
        self.start=None
        self.open=[]
        self.segments=[]
        self.ends=[]

    def _moveTo(self,p):
        if self.start is not None:
            raise ValueError("unfinished contour")
        self.start=self.point=p

    def _curveToOne(self,a,b,c):
        if not self.point==a==b==c:
            self.segments.append((self.point,a,b,c))
        self.point=c

    def _lineTo(self,p):
        if self.point!=p:
            self.segments.append((self.point,self.point,p,p))
        self.point=p

    def _closePath(self):
        self._lineTo(self.start)
        self.start=None
        self.ends.append(len(self.segments))

    def _endPath(self):
        self.open.append(len(self.ends))
        self._closePath()

    def rings(self,steps=STEPS,focus=False):
        if self.start is not None or not self.ends:
            raise ValueError("unclosed or empty drawing")
        vertices=np.array(self.segments,dtype=float)
        if not len(vertices):
            return [np.empty((0,2)) for _ in self.ends]
        if not np.isfinite(vertices).all():
            raise ValueError("nonfinite outline")
        # A straight segment emitted as a cubic is also straight.
        straight=(vertices[:,0]==vertices[:,1]).all(1)&(vertices[:,2]==vertices[:,3]).all(1)
        count=np.where(straight,1,steps)
        offset=np.r_[0,count.cumsum()]
        points=np.empty((offset[-1],2))
        points[offset[:-1]]=vertices[:,0]
        points[offset[:-1][~straight,None]+np.arange(steps)]=basis(steps,focus)[:-1]@vertices[~straight]
        split=offset[self.ends]
        return [points[a:b] for a,b in zip([0,*split[:-1]],split,strict=True)]


def check(trace,steps=STEPS,*,cubic=False,focus=False):
    result={k:[] for k in KEYS}
    result["open"]=trace.open
    rings=trace.rings(steps,focus)
    result["contours"]=len(rings)
    bad=result["degenerate"]=[i for i,p in enumerate(rings) if len(p)<3]
    if bad:
        return result
    coords=np.concatenate(rings)
    idx=np.repeat(np.arange(len(rings)),[len(p) for p in rings])
    boundary=shp.linearrings(coords,indices=idx)
    shapes=shp.polygons(boundary)
    area=shp.area(shapes)
    result["self"]=np.flatnonzero(~shp.is_simple(boundary)).tolist()
    if cubic:
        from outline_math import defects
        finding=defects(trace)
        result["curves"]={str(i):[list(p) for p in v] for i,v in finding.items()}
        result["self"]=sorted(set(result["self"])|set(finding))
    result["degenerate"]=np.flatnonzero(area==0.).tolist()
    result["pairs"]=[]
    if len(rings)>1:
        # Exclude rings from their own candidate set.
        a,b=shp.STRtree(boundary).query(boundary)
        a,b=a[a<b],b[a<b]
        cross=shp.intersects(boundary[a],boundary[b])
        result["pairs"]=np.column_stack((a[cross],b[cross])).tolist()
    if not any(result[k] for k in KEYS[:4]):
        orientation=shp.is_ccw(boundary)
        depth=np.zeros(len(rings),int)
        if len(rings)>1:
            covers=shp.contains(shapes[a],shapes[b])
            np.add.at(depth,b[covers],1)
            reverse=shp.contains(shapes[b],shapes[a])
            np.add.at(depth,a[reverse],1)
        expected=orientation[np.argmax(area)]^(depth%2==1)
        result["winding"]=np.flatnonzero(orientation!=expected).tolist()
    return result


def svg(path,steps=STEPS):
    t=Trace()
    parse_path(path,t)
    return check(t,steps)


def valid(row):
    return not any(row[key] for key in KEYS)


def audit(root,label,steps,*,cubic=False,focus=False):
    from highres import ACGJM
    start=monotonic()
    meta=root/"gj/manifest.json"
    names=[r["id"] for r in read(meta)["rows"]]
    reference=label=="source"
    if reference and cubic:
        raise ValueError("compiled integral CFF required")
    folder=root/f"proof-{label}"
    file=ACGJM if reference else folder/"gj-local-preview.otf"
    token=digest(file)
    if not reference and read(folder/"manifest.json")["font"]!=token:
        raise ValueError("proof digest mismatch")
    output=root/GROUP
    output.mkdir(exist_ok=True)
    rows=[]
    with TTFont(file) as font:
        lookup=font.getGlyphSet()
        cmap=font.getBestCmap()
        for j,name in enumerate(names):
            t=Trace(lookup)
            lookup[name if reference else cmap[0xf0000+j]].draw(t)
            row=check(t,steps,cubic=cubic,focus=focus)
            record=dict(id=name,index=j,**row)
            if not valid(row):
                record["finer"]=check(t,steps*2,cubic=cubic,focus=focus)
            rows.append(record)
            if (j+1)%512==0:
                print(label,j+1,sum(not valid(x) for x in rows),round(monotonic()-start,1),flush=True)
    config={"name":label,"font":token,"source":digest(meta),"steps":steps,
        "library":shp.__version__,"count":len(rows)}
    totals=dict(Counter(k for x in rows for k in KEYS if x[k]))
    valid_count=sum(valid(r) for r in rows)
    doc={"config":config,"clear":valid_count,"totals":totals,"rows":rows}
    tag="-cubic" if cubic else ""
    if focus:
        tag+="-ends"
        config["focus"]=True
    if cubic:
        config["cubic"]=True
    save_json(output/f"{label}-{steps}{tag}.json",doc)
    print("health",label,len(rows),valid_count,totals,round(monotonic()-start,2),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("exports",nargs="+")
    p.add_argument("--steps",type=int,default=STEPS)
    p.add_argument("--cubic",action="store_true")
    p.add_argument("--focus",action="store_true")
    a=p.parse_args()
    for k in a.exports:
        audit(a.root,k,a.steps,cubic=a.cubic,focus=a.focus)

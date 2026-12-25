"""Fix crossings in the actual CFF lattice and review shape/coverage again.

No identifiers or pristine outlines may enter these functions. Use the
starting CFF's own rasters as the default optical target. A second pass on
the measured images takes place only after freezing a cleaned batch.
"""
from io import BytesIO
from collections import Counter

import numpy as np
import pathops
from canvas_fit import raw_font
from dense_study import DENSE
from dense_fit import emit
from fontTools.pens.recordingPen import RecordingPen,replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from outline_health import Trace,check,valid
from polish import likeness
from precision import SIZE
from preflight import pack
from quality import metrics

PANELS=(24,48,128,256,512)
UNIT=SIZE*10/DENSE


def review(batch,steps=32,*,cubic=False,focus=False):
    with TTFont(BytesIO(raw_font(batch))) as font:
        lookup=font.getGlyphSet()
        cmap=font.getBestCmap()
        results=[]
        for i in range(len(batch["paths"])):
            ink=Trace(lookup)
            lookup[cmap[0xf0000+i]].draw(ink)
            results.append(check(ink,steps,cubic=cubic,focus=focus))
        return results


def snapped(path,divisions=1):
    if divisions<=0:
        raise ValueError("invalid lattice")
    raw=RecordingPen()
    parse_path(path,raw)
    q=SVGPathPen(None)
    quantum=UNIT*divisions
    def point(a):
        return tuple(np.rint(np.asarray(a)/quantum)*quantum)
    replayRecording([(key,tuple(map(point,pts))) for key,pts in raw.value],q)
    return q.getCommands()


def simplify(path):
    ink=pathops.Path()
    parse_path(path,ink.getPen())
    repaired=pathops.simplify(ink,fix_winding=True,keep_starting_points=True,clockwise=ink.clockwise)
    if not len(repaired):
        raise ValueError("clearing crossings removed the glyph")
    p=SVGPathPen(None)
    repaired.draw(p)
    return p.getCommands()


def values(path):
    current=path
    for label,grid in (("original",None),("compiled",1),("twice",2),("four",4)):
        try:
            fit=path if grid is None else snapped(path,grid)
            current=simplify(fit)
            yield label,current
        except pathops.PathOpsError:
            continue
    for j in range(3):
        try:
            current=simplify(snapped(current))
        except pathops.PathOpsError:
            break
        yield f"repeat-{j}",current


def candidates(paths):
    ids=[]; names=[]; result=[]
    for i,path in enumerate(paths):
        seen=set()
        for key,value in values(path):
            if value not in seen:
                ids.append(i);names.append(key);result.append(value)
                seen.add(value)
    return np.asarray(ids),names,result


def measurements(paths,parents,source,sizes):
    m,_,over=emit(pack(paths),sizes,DENSE,False)
    flags=np.zeros((len(paths),len(sizes)),dtype=np.uint8)
    agreement=np.zeros_like(flags,dtype=float)
    for col,s in enumerate(sizes):
        x=m[s]
        y=source[s][parents]
        agreement[:,col]=likeness(y,x)
        for j in np.flatnonzero(np.any((x>=128)!=(y>=128),axis=(1,2))):
            q=metrics(y[j],x[j])
            flags[j,col]=int(q["changed"])+8*int(q["lost"])
        for gid in over[s]:
            flags[gid-1,col]=128
    return flags,agreement


def inspect(paths,sizes=PANELS):
    base,_,_=emit(pack(paths),sizes,DENSE,False)
    ids,names,opts=candidates(paths)
    stats=review(pack(opts),64)
    status=np.array([valid(v) for v in stats])
    errors,agreement=measurements(opts,ids,base,sizes)
    observations=[]
    for i,(k,path) in enumerate(zip(names,opts,strict=True)):
        observations.append({"index":int(ids[i]),"kind":k,"path":path,"checks":stats[i],
             "valid":bool(status[i]),"misses":errors[i].tolist(),"iou":agreement[i].tolist()})
    return observations


def priority(row):
    return (sum(row["misses"]),-row["iou"][-1],-float(np.mean(row["iou"])))


def first(paths,sizes=PANELS,chunk=16):
    results=[]
    for i in range(0,len(paths),chunk):
        outcomes=inspect(paths[i:i+chunk],sizes)
        for j in range(min(chunk,len(paths)-i)):
            candidates=[r for r in outcomes if r["index"]==j and r["valid"]]
            best=min(candidates,key=priority) if candidates else None
            results.append(best)
        print("trials",i,len(results),Counter("invalid" if r is None else
            "diff" if any(r["misses"]) else "pass" for r in results),flush=True)
    return results


def assemble(parts):
    p=SVGPathPen(None)
    for path in parts:
        replayRecording(path,p)
    return p.getCommands()


def micro(path):
    """Repair crossing counter contours near one source pixel in area.

    Do not touch isolated ink or any complete tiny counter. Only intersecting
    rings are considered. Re-render before admitting even the smallest edit.
    """
    from outline_lattice import rings
    from fontTools.pens.areaPen import AreaPen
    clean=snapped(path)
    t=Trace()
    parse_path(clean,t)
    q=check(t,64)
    parts=rings(clean)
    areas=[]
    for sub in parts:
        pen=AreaPen(None)
        replayRecording(sub,pen)
        areas.append(pen.value)
    direction=np.sign(max(areas,key=abs))
    active=[i for i in {i for pair in q["pairs"] for i in pair}
            if areas[i]*direction<0 and abs(areas[i])<=(10*SIZE/512)**2]
    if not active:
        return
    for fraction in (.94,.85,.72,.57,.35):
        temp=parts.copy()
        for i in active:
            section=parts[i]
            pts=np.array([pt for _,seq in section for pt in seq])
            mid=(pts.min(0)+pts.max(0))/2
            def change(a,mid=mid):
                return tuple(mid+fraction*(a-mid))
            temp[i]=[(op,tuple(map(change,b))) for op,b in section]
        yield f"counter-{fraction}",assemble(temp)


def prune(path,extent=48.):
    """Remove a small closed spur returning to exactly the same vertex.

    Never remove the whole path or its legitimate end-to-start closure.
    """
    from outline_lattice import rings
    result=[]
    for ring in rings(snapped(path)):
        saved=[]
        for op,values in ring:
            if op!="closePath":
                key=values[-1]
                found=False
                for j in range(len(saved)-1,-1,-1):
                    if saved[j][1][-1]!=key or (j==0 and len(ring)==len(saved)+2):
                        continue
                    points=[t for _,v in saved[j+1:] for t in v]+list(values)
                    if np.max(np.ptp(points,axis=0))<=extent:
                        del saved[j+1:]
                        found=True
                    break
                if found:continue
            saved.append((op,values))
        result.append(saved if len(saved)>=3 else ring)
    return assemble(result)


def contacts(path,steps=64,focus=False):
    """Find individual contour contact points on a fine polygonal proxy."""
    import re
    import shapely as shp
    t=Trace()
    parse_path(path,t)
    contours=t.rings(steps,focus)
    q=check(t,steps,focus=focus)
    sites=[]
    for k in q["self"]:
        why=shp.is_valid_reason(shp.Polygon(contours[k]))
        m=re.search(r"\[([-0-9.e+]+) ([-0-9.e+]+)\]",why)
        if m:
            sites.append((k,np.array([float(m[1]),float(m[2])])))
    for a,b in q["pairs"]:
        left=shp.LinearRing(contours[a])
        right=shp.LinearRing(contours[b])
        pts=shp.get_coordinates(shp.intersection(left,right))
        for k in (a,b):
            sites.append((k,np.mean(pts,axis=0)))
    return sites


def nudge(path,*,width=3,steps=64,focus=False,lengths=(1,3,7,12)):
    """Move only one vertex, or the two handles adjoining that vertex."""
    from outline_lattice import rings
    base=snapped(path)
    groups=rings(base)
    sites=contacts(base,steps,focus)
    if not sites:
        return
    for k,center in sites:
        section=groups[k]
        verts=sorted({tuple(pt) for _,seq in section for pt in seq},key=lambda t:(np.linalg.norm(center-t),t))
        for vertex in verts[:width]:
            for length in lengths:
                for x,y in ((0,-1),(0,1),(-1,0),(1,0),(1,1),(-1,-1),(-1,1),(1,-1)):
                    new=(vertex[0]+x*length*UNIT,vertex[1]+y*length*UNIT)
                    modified=groups.copy()
                    modified[k]=[(op,tuple(new if tuple(t)==vertex else t for t in seq)) for op,seq in section]
                    yield f"move-{length}",assemble(modified)


def repairs(path):
    from outline_health import svg
    seen=set()
    def admit(label,candidate):
        if candidate in seen:
            return None
        seen.add(candidate)
        if valid(svg(snapped(candidate),32)):
            return label,candidate
        return None
    sources=[("base",path)]
    try:
        sources.extend([("clean",simplify(path)),("rounded",simplify(snapped(path)))])
    except pathops.PathOpsError:
        pass
    for label,base in sources:
        q=prune(base)
        if chosen:=admit(label+"-spur",q):
            yield chosen
        for name,result in micro(base):
            if chosen:=admit(label+"-"+name,result):
                yield chosen
            if chosen:=admit(label+"-trim-"+name,prune(result)):
                yield chosen
    for label,base in sources[:2]:
        count=0
        for name,change in nudge(base):
            if chosen:=admit(label+"-"+name,change):
                yield chosen
                count+=1
                if count>=24:
                    break


def single(path,sizes=PANELS):
    from itertools import islice
    counter=iter(repairs(path))
    attempts=[]
    original,_,_=emit(pack([path]),sizes,DENSE,False)
    while options:=list(islice(counter,12)):
        names,variants=zip(*options,strict=True)
        checks=review(pack(list(variants)),64)
        flags,quality=measurements(list(variants),np.zeros(len(variants),int),original,sizes)
        for j,test in enumerate(checks):
            if valid(test):
                attempts.append({"kind":names[j],"path":variants[j],"checks":test,
                    "valid":True,"misses":flags[j].tolist(),"iou":quality[j].tolist()})
        best=min(attempts,key=priority,default=None)
        if best and not any(best["misses"]):
            return best
    return min(attempts,key=priority,default=None)


def separate(path):
    """Disjoin individual visits to a pinch preserved by Boolean simplification."""
    from outline_lattice import rings
    try:
        clean=snapped(simplify(path))
    except pathops.PathOpsError:
        return
    groups=rings(clean)
    for k,sub in enumerate(groups):
        hits={}
        for j,(op,pts) in enumerate(sub[:-1]):
            end=tuple(pts[-1])
            if j==len(sub)-2 and end==tuple(sub[0][1][0]):
                continue
            hits.setdefault(end,[]).append(j)
        for (x,y),matches in hits.items():
            if len(matches)!=2:
                continue
            for distance in (1,2,4,8,16):
                for a,b in ((1,0),(0,1),(1,1),(-1,1),(-1,0),(0,-1),(-1,-1),(1,-1)):
                    for signs in ((1,0),(0,-1),(1,-1)):
                        updated=groups.copy()
                        updated[k]=sub.copy()
                        for j,sign in zip(matches,signs,strict=True):
                            change=(x+a*sign*distance*UNIT,y+b*sign*distance*UNIT)
                            indices=[j]
                            if j==0 and tuple(sub[-2][1][-1])==(x,y):
                                indices.append(len(sub)-2)
                            for n in indices:
                                cmd,points=sub[n]
                                updated[k][n]=(cmd,(*points[:-1],change))
                        yield f"pinch-{distance}",assemble(updated)

"""Fit retrieved MJ groups as coherent KAGE strokes, without pixel patches."""
import numpy as np
from band_dictionary import splits
from outline import compile_otf
from polish import likeness

TOLERANCE = 3.0
SCORE_FLOOR = .815
JITTER=(3.2,1.6,.8,.4)


def transform(pen,scale,offset):
    cols=pen.split(":")
    if int(cols[0])==99 or len(cols)<7 or len(cols)%2==0:
        raise ValueError("expected a single explicit stroke")
    for j,v in enumerate(cols[3:]):
        t=round(float(v)*scale[j%2]+offset[j%2],2)
        cols[3+j]=f"{t:g}"
    return ":".join(cols)


def replace(program,query,source,band,shift=(0.,0.,0.,0.)):
    """Carry both endpoints and all tangent controls with the same affine map."""
    a,d=query["axis"],query["flip"]
    if (a,d)!=(band["axis"],band["flip"]):
        raise ValueError("opposite side")
    lo=np.zeros(2)
    hi=np.full(2,200.)
    bound=np.full(2,200.)
    lo[a]=200.-query["span"] if d else 0.
    hi[a]=200. if d else query["span"]
    bound[a]=band["span"]
    lo+=np.asarray(shift[:2])
    hi+=np.asarray(shift[2:])
    scale=(hi-lo)/bound
    if not np.all((.58<scale)&(scale<1.62)):
        return None
    offset=lo.copy()
    if d:
        offset[a]-=scale[a]*(200.-bound[a])
    raw=program.split("$")
    template=source.split("$")
    insert=[transform(template[k],scale,offset) for k in band["idx"]]
    cut=set(query["idx"])
    if not insert or not cut or min(cut)<0 or max(cut)>=len(raw):
        raise ValueError("empty or invalid stroke group")
    kept=[pen for k,pen in enumerate(raw) if k not in cut]
    if not kept or any(raw[j].startswith("99:") for j in cut):
        raise ValueError("would replace an intact component or whole letter")
    head=min(cut)
    out=kept[:head]+insert+kept[head:]
    return "$".join(out)


def options(root,net,programs,deps,refs,*,limit=6,threshold=SCORE_FLOOR):
    requests=[]
    positions=[]
    for i,p in enumerate(programs):
        for query in splits(p,deps,tolerance=TOLERANCE):
            requests.append((refs[i],query))
            positions.append(i)
    result=[[] for _ in programs]
    for i,(_,query),matches in zip(positions,requests,net.search(requests,limit),strict=True):
        for pos,value in matches:
            if value<threshold:
                continue
            band=net.entries[pos]
            if len(band["idx"])>len(query["idx"])+2:
                continue
            draft=replace(programs[i],query,net.prog[band["master"]],band)
            if not draft or draft==programs[i]:
                continue
            result[i].append(dict(query=query,group=pos,donor=net.ids[band["master"]]["id"],
                              match=value,shift=[0.]*4,candidate=draft))
    return result


def render(inputs,deps,size):
    tiles,_,outside=compile_otf({"glyphs":inputs,"dependencies":deps,"weight":400},[size])
    return tiles[size],outside[size]


def rank(net,candidates,programs,refs,deps,*,rounds=JITTER,width=3):
    size=refs.shape[1]
    def evaluate(pool):
        slots=[(i,row) for i,values in enumerate(pool) for row in values if "fit" not in row]
        for j in range(0,len(slots),160):
            part=slots[j:j+160]
            masks,over=render([row["candidate"] for i,row in part],deps,size)
            quality=likeness(refs[[i for i,_ in part]],masks)
            for k,((i,row),score) in enumerate(zip(part,quality,strict=True)):
                row["fit"]=float(score)
                row["clip"]=k+1 in over
                row["score"]=float(score)-.000006*sum(float(x)**2 for x in row["shift"])-.002*row["clip"]
        out=[]
        for rows in pool:
            unique={}
            for row in sorted(rows,key=lambda x:-x["score"]):
                unique.setdefault((row["group"],tuple(row["query"]["idx"])),row)
            out.append(list(unique.values())[:width])
        return out
    basis=np.vstack([np.eye(4),[[1.,0,1,0],[0,1.,0,1.],[-1,0,1,0],[0,-1,0,1]]])
    directions=np.concatenate((basis,-basis))
    ranked=evaluate(candidates)
    for step in rounds:
        pool=[list(x) for x in ranked]
        for i,records in enumerate(ranked):
            for row in records:
                band=net.entries[row["group"]]
                p=net.prog[band["master"]]
                for delta in directions:
                    shift=(np.array(row["shift"])+delta*step).round(2).tolist()
                    value=replace(programs[i],row["query"],p,band,shift)
                    if value:
                        pool[i].append(dict(query=row["query"],group=row["group"],donor=row["donor"],
                                 match=row["match"],shift=shift,candidate=value))
        ranked=evaluate(pool)
    return ranked

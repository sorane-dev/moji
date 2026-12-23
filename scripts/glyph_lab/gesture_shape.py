"""Turn stroke-family logits and a chord-frame prediction into a KAGE pen.

The original handle or terminal codes are never used to propose a repair.
Retain the width bit and the exact spelling of existing endpoints.
"""
import math
import numpy as np
from comparison import read
from gesture_data import GROUP,TAGS
from gesture_eval import NAMES,adapted,independent,read_scores
from gesture_net import family
from prepare import digest
from scipy.special import softmax


def estimates(root,key,data,part,*,prior_only=False):
    folder=root/GROUP/key
    info=read(folder/"metrics.json")
    if info["source"]!=digest(folder/"result.json"):
        raise ValueError("uncalibrated score")
    prior,held=read_scores(root,key)
    mode="adapted" if part in ("peer","gj") and not prior_only else "prior"
    m,v,_=data
    mask=v.copy()
    if mode=="prior":
        predictions=prior[part]
        if part=="peer":
            mask=independent(data)[1]
    elif part=="peer":
        predictions=adapted(held,data)
        mask=independent(data)[1]
    else:
        predictions=held["gj"]
    cuts=[info["results"][mode][n]["calibration"]["cut"] for n in NAMES]
    accepted=predictions[:,0]>np.asarray(cuts)[family(m)]
    return predictions,mask,accepted


def number(v):
    return f"{v:.1f}".removesuffix(".0")


def control(pen,t,bend):
    a,b,c,d=map(float,(*pen[3:5],*pen[-2:]))
    u,v=c-a,d-b
    return (a+t*u-bend*v,b+t*v+bend*u)


def replace(pen,tag,t,bend,*,material=False):
    pieces=pen.split(":")
    if not 0<=tag<len(TAGS) or int(pieces[0]) not in (1,2,101,102):
        raise ValueError("unexpected pen")
    kind,head,tail=("1:0:0" if tag==0 else TAGS[tag]).split(":")
    new=[str(100*(int(pieces[0])//100)+int(kind)),head,tail,*pieces[3:5]]
    if kind=="2":
        if not (.02<=t<=.98 and abs(bend)<=.66):
            return None
        x,y=control(pieces,t,bend)
        if not (0.0<=min(x,y) and max(x,y)<=200.):
            return None
        a,b,c,d=map(float,(*pieces[3:5],*pieces[-2:]))
        x,y=map(number,(x,y))
        length=math.hypot(c-a,d-b)
        height=abs((float(x)-a)*(d-b)-(float(y)-b)*(c-a))/length
        # A quadratic's midpoint is only half the handle distance
        # from the chord. Reject a nominal change with a straight centreline.
        if material and height/2<1.3:
            return None
        new.extend([x,y])
    return ":".join([*new,*pieces[-2:]])


def variants(pen,prediction,*,depth=1,offsets=False,material=False):
    if len(prediction)!=len(TAGS)+3 or not np.isfinite(prediction).all():
        raise ValueError("need logits for all families and one handle")
    a=pen.split(":")
    dx,dy=float(a[-2])-float(a[3]),float(a[-1])-float(a[4])
    length=math.hypot(dx,dy)
    likelihood=softmax(prediction[1:-2])
    t,bend=prediction[-2:]
    visited=set()
    for rank,k in enumerate(np.argsort(-likelihood[1:],kind="stable")[:depth]):
        tag=int(k+1)
        moves=[(0.,0.)]
        if tag>=3 and offsets:
            moves.extend([(0.,-2.),(0.,2.),(-2.,0.),(2.,0.)])
        for d,e in moves:
            q=replace(pen,tag,t+d/length,bend+e/length,material=material)
            if q is None or q in visited:
                continue
            visited.add(q)
            yield q,{"rank":rank+1,"tag":TAGS[tag],"likelihood":float(likelihood[tag]),
                     "offset":[d,e],"projection":[float(t),float(bend)]}


def substitute(program,k,replacement):
    pens=program.split("$")
    pens[k]=replacement
    return "$".join(pens)

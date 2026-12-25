"""Estimate structural risk against the compiled CFF, including fragile pairs.

Mutual majority overlap is symmetric but not transitive. The classifier
can agree with both the compiled contour and a plausible reference while
those two fail to agree. Select individual alternative pixels in components
whose common area is within one pixel of either majority bound. Check
their actual effect against the outline, without consulting a teacher.
"""
import numpy as np
from adaptive import tiny
from comparison import read
from confidence import IMPORTANCE
from critical import sensitive, windows
from large_input import QUERY
from metrics import components,save_json
from peer_guard import Guard, policy as safeguard
from peer_request import policy as previous,process
from prepare import digest
from quality import holes,metrics
from scipy import ndimage as ndi
from scipy.special import expit
from voting import binarize

GROUP="peer-bridge"
LABEL="ask-bridge"
# Neutral and broad families of safety margins, calibrated on unseen peers.
FACTORS=(1.,2.,.5,4.)
FLOORS=(0.,.08,.25,1.)
BAND=32


def fragile(a,b,structure):
    """Pixels of a region whose majority could be lost under a simple flip.

    Removing a shared pixel decreases 2*intersection-area by one relative
    to a and two relative to b. Adding an unshared pixel only changes area.
    """
    w=int(b.max())+1
    tab=np.bincount((a*w+b).ravel(),minlength=(int(a.max())+1)*w).reshape(-1,w)
    if min(tab.shape)<2:
        return np.zeros_like(a,bool)
    counts=tab[1:,1:]
    other=counts.argmax(1)+1
    common=counts.max(1)
    ma=common*2-tab[1:].sum(1)
    mb=common*2-tab[:,1:].sum(0)[other-1]
    vulnerable=np.r_[False,(ma<=1)|(mb<=2)]
    dilate=np.r_[False,ma<=1]
    result=vulnerable[a]
    if dilate.any():
        result|=ndi.binary_dilation(dilate[a],structure=structure)
    return result


def bridge(target,compiled):
    if target.shape!=compiled.shape or target.ndim!=2:
        raise ValueError("mismatched compiled raster")
    if np.array_equal(target>=128,compiled>=128):
        return tiny(target)
    ink=fragile(components(target)[0],components(compiled)[0],np.ones((3,3),bool))
    return ink|fragile(holes(target),holes(compiled),None)


def danger(z,gray,compiled):
    if z.shape!=compiled.shape or gray.shape!=z.shape or z.ndim!=3:
        raise ValueError("wrong risk inputs")
    base=binarize(z)
    n,s,_=base.shape
    signed=(base.astype(np.float32)/127.5-1.)
    distance=np.minimum(signed*(gray.astype(np.float32)-127.5),
                        signed*(compiled.astype(np.float32)-127.5))
    idx=np.nonzero((np.abs(z)<13.)|(distance<BAND))
    match=np.zeros_like(base,bool)
    match[idx]=sensitive(windows(base,idx))
    risk=np.zeros((n,2),float)
    for j,(tile,out) in enumerate(zip(base,compiled,strict=True)):
        border=bridge(tile,out)
        # Include disagreements outside the ML precision band. Limit the
        # search to sites that can affect connectivity or mutual overlap.
        near=np.abs(z[j])<13.
        watch=(match[j]|border)&(near|(distance[j]<BAND))
        if not watch.any():
            continue
        for y,x in zip(*np.nonzero(watch),strict=True):
            trial=tile.copy()
            trial[y,x]=255-trial[y,x]
            event=metrics(trial,out)
            if not event["changed"]:
                continue
            factor=1.+IMPORTANCE*event["lost"]
            magnitude=abs(float(z[j,y,x]))
            # The usual one-flip score already covers the obvious events.
            if near[y,x] and border[y,x] and not metrics(trial,tile)["changed"]:
                risk[j,0]+=factor*expit(-magnitude)
            # A heavier tail allows for quantisation and rasterizer choices
            # shared by both synthetic probes at very fine sampling levels.
            tail=expit(-max(float(distance[j,y,x]),0.)/5.)
            risk[j,1]+=factor*max(0.,tail-expit(-magnitude))
    return risk


class Inspector(Guard):
    def __init__(self):
        super().__init__()
        self.further=[]

    def compiled(self,masks,logits,fields):
        self.further.append(np.stack([danger(logits[s],fields[f"gray{s}"],masks[s]) for s in QUERY],1))

    def all(self,actions,root):
        base=actions[previous(root)[0]]+safeguard(root)[0]*self.evidence()
        others=np.concatenate(self.further)
        return np.dstack([base,others])


def schedule(features,factor,floor):
    if features.ndim!=3 or features.shape[1:]!=(len(QUERY),3):
        raise ValueError("bad priority dimensions")
    primary,bridge_risk,margin=features.transpose(2,0,1)
    score=primary+bridge_risk+floor*margin
    scale=np.asarray(QUERY,dtype=float)/256.
    return score*(factor**scale)


def settings(root):
    return {"parent":safeguard(root)[1],"factors":list(FACTORS),"floors":list(FLOORS),
        "band":BAND,"schema":1,"sizes":list(QUERY)}


def policy(root, *, create=None):
    path=root/GROUP/"selection.json"
    cfg=settings(root)
    if create is not None:
        path.parent.mkdir(exist_ok=True)
        if path.exists():
            raise FileExistsError(path)
        winner=min(create,key=lambda v:v["loss"])
        save_json(path,{"config":cfg,"selection":winner,"validation":create})
    doc=read(path)
    if doc["config"]!=cfg or doc["selection"]!=min(doc["validation"],key=lambda v:v["loss"]) or [
        (v["factor"],v["floor"]) for v in doc["validation"]]!=[(a,b) for a in FACTORS for b in FLOORS]:
        raise ValueError("changed priority model")
    return doc["selection"],digest(path)


def predict(root,features):
    d,_=policy(root)
    return schedule(features,d["factor"],d["floor"])


def inputs(root,raw):
    inspector=Inspector()
    batch,moves,predicted,actions=process(root,raw,inspector=inspector)
    return batch,moves,predicted,predict(root,inspector.all(actions,root))

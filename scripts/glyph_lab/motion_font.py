"""Write an experimental single-axis CFF2 with absolute displacement masters."""
from pathlib import Path
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString
import numpy as np

from highres import ACGJM
from motion_geometry import ASCENT,UPEM
from prepare import SOURCES

FAMILY="Moji Outline Study"
POST="MojiOutlineStudy"
MASTER_NAMES={300:"Light",400:"Regular",500:"Medium",700:"Bold"}
PEAK=round(16384/3)/16384
REGIONS=[{"wght":(-1.,-1.,0.)},{"wght":(0.,PEAK,1.)},{"wght":(PEAK,1.,1.)}]
NOTICES=(ACGJM.with_name("LICENSE"),SOURCES/"fonts/NotoSerif-LICENSE")


def charstring(item,shifts):
    """One blend per relative vector. Each (x,y) pair has three axis deltas."""
    if shifts.shape!=(item.ends[-1],3,2) or not np.issubdtype(shifts.dtype,np.integer):
        raise ValueError("expected three integer masters per on-curve point")
    xy=item.base
    changes=shifts[item.handles]
    # CFF2 implicitly closes each path. When there is a closing cubic the
    # final two handles require an explicit return to the start.
    cursor=0
    order=[]
    codes=[]
    for n in item.loop_sizes:
        order.extend(range(cursor,cursor+n))
        codes.append("rmoveto")
        i=cursor+1
        while i<cursor+n:
            if item.tags[i]==1:
                codes.append("rlineto")
                i+=1
            else:
                codes.extend((None,None,"rrcurveto"))
                i+=3
        if i==cursor+n+1:
            order.append(cursor)
        elif i!=cursor+n:
            raise ValueError("unmatched segment")
        cursor+=n
    if len(order)!=len(codes):
        raise ValueError("incorrect cubic encoding")
    coords=np.column_stack((xy,changes.transpose(0,2,1).reshape(len(xy),6)))[order]
    diffs=np.diff(coords,prepend=np.zeros((1,8),np.int64),axis=0)
    if np.max(np.abs(diffs))>32767:
        raise ValueError("outside Type 2 integer range")
    items=[]
    for code,(x,y,a,b,c,d,e,f) in zip(codes,diffs.tolist(),strict=True):
        if a or b or c or d or e or f:
            items.extend([x,y,a,b,c,d,e,f,2,"blend"])
        else:
            items.extend([x,y])
        if code:
            items.append(code)
    return T2CharString(program=items)


def build(file,entries):
    """Use a new internal name and local PUA mapping. No public assignment."""
    source=NOTICES[0].read_text(encoding="utf-8")
    names=[".notdef"]
    chars={names[0]:T2CharString(program=[])}
    horizontal={names[0]:(UPEM,0)}
    vertical={names[0]:(UPEM,0)}
    for i,(item,delta) in enumerate(entries):
        name=f"proof{i+1:04}"
        chars[name]=charstring(item,delta)
        names.append(name)
        horizontal[name]=(UPEM,int(item.base[:,0].min()))
        vertical[name]=(UPEM,int(ASCENT-item.base[:,1].max()))
    if len(names)<2 or len(names)>65535:
        raise ValueError("invalid font size")
    b=FontBuilder(UPEM,isTTF=False)
    b.setupGlyphOrder(names)
    b.setupCharacterMap({0xf0000+i:name for i,name in enumerate(names[1:])})
    b.setupHorizontalMetrics(horizontal)
    b.setupHorizontalHeader(ascent=ASCENT,descent=ASCENT-UPEM,lineGap=0)
    b.setupVerticalMetrics(vertical)
    b.setupVerticalHeader(ascent=UPEM//2,descent=-UPEM//2,lineGap=0)
    b.setupVerticalOrigins({},defaultVerticalOrigin=ASCENT)
    b.setupNameTable(dict(familyName=FAMILY,styleName="Regular",psName=POST+"-Regular",
        fullName=FAMILY+" Regular",uniqueFontIdentifier="0.100;MOJI;"+POST+"-Regular",
        version="Version 0.100",copyright=source.splitlines()[0],
        description="Local PUA study. Reconstructed from glyph images with learned outline motion.",
        licenseDescription=source,licenseInfoURL="https://openfontlicense.org"),mac=False)
    b.setupOS2(sTypoAscender=ASCENT,sTypoDescender=ASCENT-UPEM,sTypoLineGap=0,
        usWinAscent=ASCENT,usWinDescent=UPEM-ASCENT,usWeightClass=400,fsType=0,
        fsSelection=(1<<6)|(1<<7),version=4)
    b.setupPost(keepGlyphNames=False)
    b.setupFvar([("wght",300,400,700,"Weight")],
        [dict(location={"wght":k},stylename=s,postscriptfontname=POST+"-"+s) for k,s in MASTER_NAMES.items()])
    b.setupStat([dict(tag="wght",name="Weight",ordering=0,
        values=[dict(value=w,name=s,flags=2 if w==400 else 0) for w,s in MASTER_NAMES.items()])])
    b.setupCFF2(chars,regions=REGIONS)
    b.setupMaxp()
    b.font["head"].fontRevision=.1
    b.font["head"].created=b.font["head"].modified=3849120000
    b.font.recalcTimestamp=False
    tmp=Path(file).with_suffix(".tmp")
    b.save(tmp)
    tmp.replace(file)
    return len(names)-1

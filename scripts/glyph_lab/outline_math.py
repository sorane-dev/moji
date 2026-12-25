"""Additional algebraic checks for an individual compiled cubic Bézier.

Keep this independent of the subdivision used between distinct segments.
Coordinates here are in the unscaled integral CFF lattice. Python integers
avoid cancellation of the discriminant for very short retraced arcs.
"""

from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.svgLib.path import parse_path


def diff(p,q):
    return int(p[0])-int(q[0]),int(p[1])-int(q[1])


def cross(a,b):
    return a[0]*b[1]-a[1]*b[0]


def folded(p,q,r,s):
    """Return 'back' for a retraced line and 'loop' for distinct parameters."""
    d=diff(q,p)
    e=diff(r,q)
    f=diff(s,r)
    a=diff(diff(f,e),diff(e,d))
    b=tuple(3*v for v in diff(e,d))
    c=tuple(3*v for v in d)
    den=cross(a,b)
    if den==0:
        if cross(d,e) or cross(e,f) or cross(d,f):
            return None
        # The derivative of a straight cubic must keep its sign throughout.
        k=0 if d[0] or e[0] or f[0] else 1
        sign=1 if s[k]>=p[k] else -1
        x,y,z=sign*d[k],sign*e[k],sign*f[k]
        if min(x,z)<0 or (y<0 and y*y>x*z):
            return "back"
        return None
    # Divide B(t)-B(s) by t-s. Write u=t+s, w=u^2-ts.
    # Then a*w + b*u + c = 0. Test 0<=t<s<=1 without square roots.
    u=-cross(a,c)
    w=cross(b,c)
    if den<0:
        den,u,w=-den,-u,-w
    if not 0<u<2*den or 4*w*den<=3*u*u:
        return None
    prod=u*u-w*den
    if prod<0 or prod<(u-den)*den or (prod==0 and u==den):
        return None
    return "loop"


def defects(trace):
    trouble={}
    lo=0
    for ring,end in enumerate(trace.ends):
        for j in range(lo,end):
            p,q,r,s=trace.segments[j]
            if p==q and r==s:
                continue
            issue=folded(p,q,r,s)
            if issue:
                trouble.setdefault(ring,[]).append((j,issue))
        lo=end
    return trouble


def straighten(snapped,unit,*,line=True):
    """Operate only on retraced lines in a snapped CFF candidate."""
    pen=RecordingPen()
    parse_path(snapped,pen)
    result=SVGPathPen(None)
    buffer=[]
    def grid(p):
        return tuple(int(round(x/unit)) for x in p)
    last=None
    for tag,pts in pen.value:
        if tag=="curveTo" and folded(*map(grid,(last,*pts)))=="back":
            if line:
                tag,pts="lineTo",pts[-1:]
            else:
                a,b,c=pts
                segment=(last,c)
                def clamp(p):
                    return min(segment,key=lambda q: (q[0]-p[0])**2+(q[1]-p[1])**2) if any(
                        not min(u,v)<=t<=max(u,v) for u,v,t in zip(last,c,p,strict=True)) else p
                pts=(clamp(a),clamp(b),c)
        buffer.append((tag,pts))
        if pts:
            last=pts[-1]
    replayRecording(buffer,result)
    return result.getCommands()

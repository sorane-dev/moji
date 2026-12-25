"""Compare outline formats on the same estimated drawing, without source outlines."""
from io import BytesIO

import freetype as ft
import numpy as np
from browser_audit import START
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from outline import set_origin
from prepare import render


def convert(cff,grid,tol,*,reverse=True):
    if not 512<=grid<=16384 or not 0<tol<=8:
        raise ValueError("invalid em grid or tolerance")
    glyphs={".notdef":TTGlyphPen(None).glyph()}
    codes={}
    with TTFont(BytesIO(cff)) as f:
        lookup=f.getGlyphSet()
        scale=grid/f["head"].unitsPerEm
        cmap=f.getBestCmap()
        if set(cmap)!=set(range(START,START+len(cmap))):
            raise ValueError("only internal proof fonts are supported")
        for u,g in sorted(cmap.items()):
            name=f"probe{u-START}"
            dest=TTGlyphPen(None)
            curves=Cu2QuPen(dest,tol*(grid/2048),reverse_direction=reverse)
            lookup[g].draw(TransformPen(curves,(scale,0,0,scale,0,0)))
            glyphs[name]=dest.glyph(dropImpliedOnCurves=True)
            codes[u]=name
    fb=FontBuilder(grid,isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(codes)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({name:(grid,getattr(g,"xMin",0)) for name,g in glyphs.items()})
    asc=round(.88*grid)
    fb.setupHorizontalHeader(ascent=asc,descent=asc-grid)
    fb.setupNameTable({"familyName":"Local Quadratic Study","styleName":"Regular",
                       "psName":"LocalQuadraticStudy","fullName":"Local Quadratic Study"})
    fb.setupOS2(sTypoAscender=asc,sTypoDescender=asc-grid,usWinAscent=asc,usWinDescent=grid-asc)
    fb.setupPost()
    fb.setupMaxp()
    fb.font.recalcTimestamp=False
    fb.font["head"].created=fb.font["head"].modified=2082844800
    data=BytesIO()
    fb.save(data)
    return data.getvalue()


def images(font,n,sizes):
    face=ft.Face(BytesIO(font))
    actual={}
    over={}
    for s in sizes:
        set_origin(face,s)
        over[s]=[]
        actual[s]=np.stack([render(face,face.get_char_index(START+i),s,over[s]) for i in range(n)])
    return actual,over

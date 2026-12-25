"""Render a local proof of selected KAGE transfers through the font compiler."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from comparison import read
from fidelity import Master
from outline import compile_otf
from scale_data import teach
from terminal_data import source


def sheet(root,items,path,*,face="400",side=162,columns=2):
    entries,_,deps,font=source(root,"gj")
    rows=[entries[q["i"]] for q in items]
    if any(a["id"]!=b["id"] for a,b in zip(rows,items,strict=True)):
        raise ValueError("misaligned sheet")
    teacher=Master(font,rows)
    refs=teach(teacher,side)
    lines=[q[k] for q in items for k in ("original","candidate")]
    glyphs,_,_=compile_otf({"glyphs":lines,"dependencies":deps,
        "weight":400 if face=="gothic" else int(face),"gothic":face=="gothic"},[side])
    w,h=3*(side+9)+24,side+41
    paper=Image.new("RGB",(w*columns,h*((len(rows)+columns-1)//columns)),"#FFFFFF")
    draw=ImageDraw.Draw(paper)
    font=ImageFont.load_default(size=14)
    for i,row in enumerate(items):
        x,y=i%columns*w+10,i//columns*h+8
        diff=row["variation"]["mincho"]["iou"]*100
        draw.text((x+5,y),row["id"].upper(),font=font,fill="#344b50")
        draw.text((x+side+14,y),f"{row['donor'].upper()}   {diff:+.1f} pp",font=font,fill="#00756d")
        draw.text((x+2*side+24,y),"GJ reference",font=font,fill="#645547")
        for k,mask in enumerate([*glyphs[side][2*i:2*i+2],refs[i]]):
            paper.paste(Image.fromarray(255-mask),(x+k*(side+9),y+22))
        draw.line((x,y+h-10,x+w-20,y+h-10),fill="#dce1df")
    paper.save(path)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("file",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--start",type=int,default=0)
    p.add_argument("--count",type=int,default=10)
    p.add_argument("--side",type=int,default=162)
    p.add_argument("--columns",type=int,default=2)
    p.add_argument("--face",default="400",choices=("400","300","700","gothic"))
    a=p.parse_args()
    items=read(a.file)["rows"][a.start:a.start+a.count]
    sheet(a.root,items,a.out,columns=a.columns,face=a.face,side=a.side)

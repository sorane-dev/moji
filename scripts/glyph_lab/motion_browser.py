"""Audit the real variable WOFF2 in Chrome. Keep proof images local to the page."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from canvas_fit import chrome as executable
from check_type_proof import chrome
from comparison import read
from metrics import save_json
from motion_verify import controls
from motion_source import SOURCE
from prepare import digest
from type_proof import font_entry

SIZES=(24,48,128)
TEST=(300,350,400,450,500,550,600,650,700)

SCRIPT="""
<!doctype html><html><meta charset="utf-8"><body><script>
"use strict";
const D=@@DATA@@;
@@LOADER@@
(async()=>{
 const [face,regular]=await Promise.all([load(D.variable),load(D.base)]);
 const scores={};
 for(const size of D.sizes){
   const columns=20,side=size+6,blank=[],over=[],same=[],diff=[],drop=[],ink={};
   const canvas=document.createElement("canvas");canvas.width=side*columns;canvas.height=side;
   const ctx=canvas.getContext("2d",{willReadFrequently:true});
   function row(i,n,key,w){
     ctx.clearRect(0,0,canvas.width,canvas.height);
     ctx.font=w+' '+size+'px "'+key+'"';ctx.textRendering="geometricPrecision";
     ctx.textBaseline="alphabetic";ctx.fontKerning="none";
     for(let j=0;j<n;j++){
       const char=String.fromCodePoint(0xf0000+i+j);
       if(Math.abs(ctx.measureText(char).width-size)>.1)throw Error("advance");
       ctx.fillText(char,j*side+3,3+size*.88);
     }
     return ctx.getImageData(0,0,canvas.width,canvas.height).data;
   }
   for(let i=0;i<D.count;i+=columns){
     const n=Math.min(columns,D.count-i);
     const master=row(i,n,regular,400);
     let last=null,plain=null;
     for(const w of D.weights){
       const data=row(i,n,face,w),stats=[];
       for(let j=0;j<n;j++){
         let total=0,outer=0,delta=0,identical=true;
         for(let y=0;y<side;y++){
           let k=4*(y*canvas.width+j*side)+3;
           for(let x=0;x<side;x++,k+=4){
             total+=data[k];
             if(x<3||x>=side-3||y<3||y>=side-3)outer+=data[k];
             if(w===400)delta+=Math.abs(master[k]-data[k]);
             if(w===700&&data[k]!==plain[k])identical=false;
           }
         }
         if(outer)over.push([i+j,w,outer]);
         if(!total)blank.push([i+j,w]);
         if(delta)diff.push([i+j,delta]);
         if(last&&total<last[j])drop.push([i+j,w,last[j]-total]);
         if(w===700&&identical)same.push(i+j);
         stats.push(total);
         ink[w]=(ink[w]||0)+total;
       }
       if(w===300)plain=data;
       last=stats;
     }
   }
   scores[size]={over,blank,diff,drop,same,ink};
 }
 document.body.textContent="OK"+JSON.stringify(scores);
})().catch(e=>document.body.textContent="ERROR "+e);
</script></body></html>
"""


def loader():
    shared=Path(__file__).with_name("type_proof.html").read_text()
    code=shared[shared.index("const cache=new Map()"):shared.index("const categories=")]
    expr="new FontFace(name,data.buffer)"
    if code.count(expr)!=1:
        raise ValueError("changed font loader")
    return code.replace(expr,'new FontFace(name,data.buffer,token===D.variable.sha?{weight:"300 700"}:{})')


def sources(root,label):
    otf,_,ids=controls(root,label)
    variable=otf.with_suffix(".woff2")
    original=root/f"proof-{SOURCE}"
    file=original/"gj-local-preview.woff2"
    audit=read(root/"browser"/(SOURCE+".json"))
    if digest(file)!=audit["font"] or [q["id"] for q in audit["results"]["rows"]]!=ids:
        raise ValueError("unknown WOFF2")
    return dict(variable=font_entry(root,variable,digest(variable)),
        base=font_entry(root,file,digest(file)),count=len(ids))


def run(root,label):
    cfg=sources(root,label)
    cfg.update(sizes=list(SIZES),weights=list(TEST))
    page=SCRIPT.replace("@@DATA@@",json.dumps(cfg)).replace("@@LOADER@@",loader())
    result=chrome(root,page,["--dump-dom","--window-size=1200,900"])
    done=re.search("<body>OK([^<]+)</body>",result)
    if not done:
        raise ValueError(result[-250:])
    report=json.loads(done[1])
    for s,data in report.items():
        print(label,s,{k:len(v) for k,v in data.items() if k!="ink"},data["ink"],flush=True)
    save_json(root/"motion"/label/"chrome.json",dict(source=cfg,
        chrome=subprocess.check_output([executable(),"--version"],text=True).strip(),report=report))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("label")
    a=p.parse_args()
    run(a.root,a.label)

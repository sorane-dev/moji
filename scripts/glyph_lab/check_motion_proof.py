"""Check the local specimen, including the actual registered faces and controls."""
from pathlib import Path
import argparse

from check_type_proof import chrome

SCRIPT="""
main().then(async()=>{
 function ok(b,msg){if(!b)throw Error(msg)}
 await document.fonts.ready;
 ok($("work").hidden===false&&Object.keys(names).length===5,"missing font");
 const vf=Array.from(document.fonts).find(x=>x.family===names.variable);
 ok(vf.status==="loaded"&&vf.weight==="300 700","missing variation");
 function viewport(){
  ok(document.documentElement.scrollWidth<=innerWidth,"overflow");
  for(const el of document.querySelectorAll(".glyph"))ok(el.clientWidth>=el.scrollWidth,"cropped");
 }
 const glyph=active;
 ok($("vary").textContent===variable(active)&&$("ref").textContent===original(active),"wrong letter");
 for(const w of [300,350,400,485,540,600,619,700]){
   $("weight").value=w;$("weight").dispatchEvent(new Event("input"));
   ok(getComputedStyle($("vary")).fontWeight===String(w),"wrong weight");
   ok($("old").style.fontFamily===names[oldWeight(w)]&&$("oldRun").textContent===$("varyRun").textContent,"old");
   ok($("vary").style.fontFamily===names.variable&&$("ref").style.fontFamily===names.original,"variable");
   ok($("shelf").querySelector("span").style.fontWeight===String(w),"shelf weight");
   viewport();
 }
 $("rail").firstElementChild.click();ok(weight()===300,"rail");
 $("presets").children[1].click();ok(weight()===400,"regular");
 for(const n of [16,24,32,48,72,96,128]){$("size").value=n;line();viewport()}
 step(-1);ok(active===rows.at(-1),"wrap");
 step(1);ok(active===glyph,"return");
 turn(1);ok(active===rows[pageSize]&&start===pageSize,"page 2");
 step(-1);ok(active===rows[pageSize-1]&&start===0,"previous");
 for(const v of $("filter").options){
   $("filter").value=v.value;shelf();
   ok(rows.length>0&&rows.every(filters[v.value][1]),"filter");
   if(v.value!=="all")ok(!$("caveat").hidden,"understated");
   viewport();
 }
 $("filter").value="all";$("query").value="zz";shelf();ok(!rows.length&&$("next").disabled,"empty");
 $("query").value=glyph.id.toLowerCase();shelf();
 ok(active===glyph&&rows.length===1&&location.hash==="#"+glyph.id,"single");
 ok(!D.routes||$("paths").hash===location.hash,"paths link");
 $("query").value="";shelf();ok(rows.length===D.count,"all");
 document.body.textContent="SUCCESS "+D.count+" "+vf.weight;
}).catch(e=>{document.body.textContent="FAILED "+e});
"""


def run(file):
    source=file.read_text()
    end=source.index("main().catch(e=>")
    text=source[:end]+SCRIPT+"\n</script></body></html>"
    for width in (1350,779,414,360):
        value=chrome(file.resolve().parent,text,["--dump-dom",f"--window-size={width},1024"])
        print(width,value[-160:],flush=True)
        if "<body>SUCCESS " not in value[-200:]:
            raise ValueError("specimen test failed")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("file",type=Path)
    run(p.parse_args().file)

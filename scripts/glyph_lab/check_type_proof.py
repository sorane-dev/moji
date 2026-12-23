"""Exercise local font uploads, paging, real outlines and filters in headless Chrome."""
from pathlib import Path
import subprocess,tempfile,argparse
from canvas_fit import chrome as executable

check="""
(async()=>{
function ok(t,tag){if(!t)throw Error(tag)}
let changed=[];
for(let k of ["400","300","700","gothic"]){
 $("face").value=k;await display();
 ok(names.length===3&&$("status").textContent==="", $("status").textContent);
 ok($("shelf").children.length===Math.min(D.rows.length,PAGE), "missing rows");
 const read=(font,c,side)=>raster(font,c,side).getContext("2d").getImageData(0,0,side,side).data;
 let count=0;
 for(const row of D.rows) {
  let [a,b]=names.map(name=>read(name,char(row),256));
  ok(a.some(v=>v===255)&&b.some(v=>v===255),"empty");
  count+=a.some((v,i)=>v!==b[i])?1:0;
 }
 changed.push(k+"="+count);
 for(const id of Array.from($("kind").options,o=>o.value)){
  $("kind").value=id;showList();ok(rows.length>0,"none");step(1);step(-1);$("zoom").click();$("zoom").click();
 }
 $("kind").value="all";$("find").value="753333";showList();ok(rows.length===0,"filter");
 $("find").value=D.rows[0].id;showList();ok(rows.length===1&&current.id===D.rows[0].id,"single");
 $("find").value="";showList();
 for(const s of [16,24,32,48,72,96,128]){$("size").value=s;line();ok($("rowA").textContent===$("rowB").textContent,"strip")}
 ok(document.body.scrollWidth<=innerWidth,"viewport");
}
const targetLetter=D.rows[0].id;
if(D.registered&&current.warnings){ok(!$("check").hidden&&$("signals").children.length===8,"missing warnings");$("check").open=true;ok(document.body.scrollWidth<=innerWidth,"signal overflow")}
if(D.rows.length>PAGE){current=rows[0];showList();turn(1);ok(current===rows[PAGE],"next page");turn(-1)}
mode(true);await display();
ok($("status").textContent===""&&rows.length===2709,"direct "+$("status").textContent);
current=rows[0];showList();const start=pageStart;turn(1);ok(current===rows[start+150],"page");
step(-1);ok(current===rows[start+149],"back");
$("find").value=targetLetter;showList();ok(rows.length===1&&current.id===targetLetter,"real");
mode(false);await display();ok(current.id===targetLetter&&rows.length===D.rows.length,"same letter");
ok(document.body.scrollWidth<=innerWidth,"direct viewport");
document.body.textContent="SUCCESS "+changed.join(" ");
})().catch(e=>{document.body.textContent="FAILED "+e});
"""
def chrome(root,source,options):
    with tempfile.TemporaryDirectory(dir=root/'markup') as tmp,tempfile.NamedTemporaryFile(dir=root,suffix='.html',mode='w') as t:
        t.write(source);t.flush()
        cmd=[str(executable()),'--headless','--disable-gpu','--no-first-run','--disable-background-networking','--disable-sync','--disable-extensions','--user-data-dir='+tmp,'--virtual-time-budget=15000',*options,Path(t.name).as_uri()]
        return subprocess.run(cmd,capture_output=True,check=True,timeout=145).stdout.decode()
def run(file):
    src=file.read_text()
    root=file.resolve().parent
    if "const D=" not in src:
        raise ValueError("not an exported proof")
    for side in (1280,414):
        page=src.replace("display();\n</script>",check+"\n</script>")
        response=chrome(root,page,["--dump-dom","--window-size="+str(side)+",1080"])
        print(file.name,side,response[-178:],flush=True)
        if "<body>SUCCESS " not in response[-240:]:
            raise RuntimeError("unverified type proof")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("files",type=Path,nargs="+")
    for file in p.parse_args().files:
        run(file)

const el = id => document.getElementById(id);
const all = q => Array.from(document.querySelectorAll(q));
const numeric = v => v.toLocaleString("en-US");
const pageSize=60;
const names={fixed:"構造を回復",remaining:"差が残る",steady:"両方で一致",worse:"新しい差"};
let selected=0, scale=0, mode="fix", visible=[];
function renderSample(item, region) {
  const n=region.px,area=n*n;
  const raw=atob(samples[item.index+"_"+n]);
  if(raw.length!==area*3)throw Error("invalid comparison");
  const pixels=Uint8Array.from(raw,c=>c.charCodeAt(0));
  all("figure canvas").forEach((canvas,k)=>{
    canvas.width=canvas.height=n;
    const ctx=canvas.getContext("2d");
    const image=ctx.createImageData(n,n);
    for(let j=0;j<area;j++) {
      const c=colors(pixels,j,area,k,mode);
      image.data[4*j]=c[0];image.data[4*j+1]=c[1];
      image.data[4*j+2]=c[2];image.data[4*j+3]=255;
    }
    ctx.putImageData(image,0,0);
  });
  el("caption").textContent=labelOf(region)+(region.pass?" → 構造一致":"　要確認");
  el("legend").innerHTML=({
    fix:'追加後に<i class="teal"></i>増えた墨<i class="rust"></i>除いた墨',
    guide:'原字に対して<i class="teal"></i>墨が不足<i class="rust"></i>墨が過剰',
    binary:"濃度128以上の画素を黒で表示",
    tone:"FreeTypeの濃淡をそのまま拡大"
  })[mode];
  el("measure").textContent="FreeType 実測　"+n+"px　白黒の変化 "+numeric(region.delta)+"画素";
  el("info").textContent="IoU "+region.before.toFixed(4)+" → "+region.after.toFixed(4);
}
function focusItem() {
  if(selected<0)return;
  const item=rows[selected], k=bucket(item);
  const region=item.sizes.find(r=>r.px===scale);
  el("name").textContent=item.name;
  el("kind").textContent=(item.cursive?"崩し字候補":"一般漢字")+"　U+"+(0xf0000+selected).toString(16).toUpperCase();
  el("method").textContent=item.inputs.length?"追加した画像　"+item.inputs.join("・")+"px":"512px 1枚のみ";
  el("status").textContent=names[k];el("status").className="badge"+(item.fail.length?" warn":"");
  el("position").textContent=numeric(visible.indexOf(item)+1)+" / "+numeric(visible.length);
  const tabs=el("scales");
  tabs.replaceChildren();
  for (const n of [...item.sizes.map(r=>r.px),0]) {
    const b=document.createElement("button");
    b.setAttribute("aria-pressed",String(n===scale));
    b.textContent=n?n+"px":"ブラウザ表示";
    b.onclick=()=>{scale=n;focusItem()};
    tabs.append(b);
  }
  el("modes").hidden=!region;
  for(const b of all("#modes button"))b.setAttribute("aria-pressed",String(b.dataset.mode===mode));
  for(const c of all("figure canvas"))c.hidden=!region;
  for(const a of all(".letter")){
    a.hidden=!!region;
    a.querySelector("span").textContent=String.fromCodePoint(0xf0000+selected);
  }
  if(region)renderSample(item,region);
  else{
    el("caption").textContent="ブラウザのフォント描画";
    el("legend").textContent="実測画像とは点や線の見え方が異なる場合があります";
    el("measure").textContent="FreeType での判定　"+(item.fail.length?item.fail.join("・")+"px に差あり":"5サイズで構造一致");
    el("info").textContent="U+"+(0xf0000+selected).toString(16).toUpperCase();
  }
}
function renderList() {
  const empty=visible.length===0, page=Math.max(0,Math.floor(visible.findIndex(r=>r.index===selected)/pageSize));
  el("empty").hidden=!empty;
  el("stage").hidden=empty;
  el("position").textContent=empty?"0 件":"";
  el("prevPage").disabled=page===0;
  el("nextPage").disabled=(page+1)*pageSize>=visible.length;
  el("page").textContent=empty?"0 / 0":(page+1)+" / "+Math.ceil(visible.length/pageSize);
  el("back").disabled=el("next").disabled=visible.length<2;
  el("grid").replaceChildren();
  el("grid").dataset.face=el("face").value;
  for(const row of visible.slice(page*pageSize,(page+1)*pageSize)) {
    const b=document.createElement("button"),v=document.createElement("span"),tag=document.createElement("small");
    v.textContent=String.fromCodePoint(0xf0000+row.index);
    tag.textContent=row.name;
    b.setAttribute("aria-pressed",String(row.index===selected));
    b.setAttribute("aria-label",row.name+"　"+names[bucket(row)]);
    b.onclick=()=>{
      choose(row.index);
      el("stage").scrollIntoView({block:"nearest"});
    };
    b.append(v,tag);
    el("grid").append(b);
  }
  focusItem();
}
function choose(index) {
  selected=index;
  scale=rows[index]?.sizes[0]?.px||0;
  renderList();
}
function refresh() {
  visible=listOf(rows,el("group").value,el("search").value);
  choose(visible[0]?.index??-1);
}
function move(delta) {choose(position(visible,selected,delta))}
function jump(k){
  const p=Math.floor(visible.findIndex(r=>r.index===selected)/pageSize);
  const item=visible[(p+k)*pageSize];
  if(item)choose(item.index);
}
el("face").onchange=()=>{el("grid").dataset.face=el("face").value};
el("prevPage").onclick=()=>jump(-1);
el("nextPage").onclick=()=>jump(1);
el("back").onclick=()=>move(-1);el("next").onclick=()=>move(1);
el("group").onchange=refresh;
el("search").oninput=()=>{if(el("search").value)el("group").value="all";refresh()};
el("reset").onclick=()=>{el("search").value="";el("group").value="all";refresh()};
for(const b of all("#modes button"))b.onclick=()=>{mode=b.dataset.mode;focusItem()};
document.addEventListener("keydown",e=>{
  if(e.altKey||e.ctrlKey||e.metaKey||["INPUT","SELECT"].includes(e.target.tagName))return;
  if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
    e.preventDefault();move(e.key==="ArrowLeft"?-1:1);
  }
});
function locationChanged(){
  const id=location.hash.slice(1).toUpperCase();
  if(/^GJ[0-9]{6}$/.test(id)&&rows.some(r=>r.name===id)){
    el("group").value="all";el("search").value=id;
  }
  refresh();
}
window.addEventListener("hashchange",locationChanged);
locationChanged();

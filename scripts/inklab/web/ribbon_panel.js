
// The overlay describes the reading of the first draft. The independently
// read final design is kept separate so it cannot condition its own target.
const rChoice=new Map(),rPrinted=new WeakMap();
let rTrait=0,rLook="ink",rTraces=true,rMore=false;
const rKey=r=>r.c+"."+r.k;
const rAt=r=>r.analysis?.requests.findIndex(m=>m.id===rChoice.get(rKey(r)));
const rIndex=r=>Math.max(0,rAt(r)??0);
const rDefaults=()=>[1,0,0,0,0];
const rPercent=x=>Math.round(x*100)+"%";
const rNames=["傾き","反り","うねり","位置","中心","長さ","太さ","強弱","膨らみ","端の重さ"];
const rTune={0:1,1:2,6:3,3:4};
const rSimple=[0,1,6,3];
function rFinal(row){
  if(!rPrinted.has(row)){
    const a=shapeMask(studio.ops,row).ink;
    const ink=Uint8Array.from(a,v=>clampValue(Math.round(v*255),0,255));
    rPrinted.set(row,penMotion.reader.observe(row.c,ink));
  }
  return rPrinted.get(row);
}
function rVal(t,x){
  if(x==null)return "—";
  if(!t)return (Math.atan(x)*180/Math.PI).toFixed(1)+"°";
  if(t===6)return Math.exp(x).toFixed(1);
  if(t>=3&&t<=5)return x.toFixed(1);
  return (100*x).toFixed(1)+"%";
}
function rRefresh(){
  updateStage();renderInspector();
}
function rSelect(row,id){
  rChoice.set(rKey(row),id);rTraces=true;rRefresh();
}
function rTrace(m,k,margin=0){
  const a=m.row,u=a[1]+a[2]*(.035+.93*k/32),v=a[18+k]+margin*a[51+k];
  return m.axis?[v,u]:[u,v];
}
function rCoords(m,margin=0){
  return Array.from({length:33},(_,j)=>rTrace(m,j,margin));
}
function rOverlay(row){
  const layer=el("accentLayer");
  if(!rTraces||!row.analysis)return;
  const {requests}=row.analysis,spots=[];
  const index=rIndex(row);
  // Keep one numbered handle accessible from the side of each stroke.
  const tags=[];
  for(const [n,m] of requests.entries()){
    const focused=n===index;
    const call=()=>run(()=>rSelect(row,m.id));
    const g=icon("g",{"data-stroke":m.id,"class":"rCurve"});
    g.onclick=call;
    if(focused){
      const points=[...rCoords(m,.5),...rCoords(m,-.5).reverse()].join(" ");
      g.append(icon("polygon",{points,fill:"#e99850",opacity:".27"}));
    }
    const points=rCoords(m).join(" ");
    const line=icon("polyline",{points,stroke:focused?"#ffb36b":"#60cfc1",
        "stroke-width":focused?".89":".55","stroke-linecap":"round",fill:"none"});
    g.append(line,icon("polyline",{points,stroke:"transparent","stroke-width":6,fill:"none"}));
    layer.append(g);
    let at,anchor;
    for(const k of [0,32,5,26,16,11,21]){
      anchor=rTrace(m,k);
      const d=k>16?7:-7;
      at=anchor.map((x,i)=>clampValue(x+(m.axis===i?d:0),1,127));
      if(!spots.some(p=>Math.hypot(p[0]-at[0],p[1]-at[1])<10))break;
    }
    spots.push(at);
    const [x,y]=at;
    const color=focused?"#a63b19":"#006456";
    const label=icon("g",{"data-label":m.id,"class":"rMark"});
    label.onclick=call;
    label.append(icon("line",{x1:anchor[0],x2:x,y1:anchor[1],y2:y,stroke:color,"stroke-width":.64}),
      icon("circle",{cx:x,cy:y,r:4,fill:color,stroke:"white","stroke-width":.55}));
    const number=icon("text",{x,y:y+1.58,"text-anchor":"middle","font-size":"4.6","font-weight":"700",fill:"white"});
    number.textContent=String(n+1);
    label.append(number,icon("circle",{cx:x,cy:y,r:5.2,fill:"transparent"}));
    tags.push(label);
  }
  layer.append(...tags);
}
function rSet(change,notice){
  rLook="ink";
  revisePage((s,cfg)=>change(cfg.strokes),notice||"画を調整しました。組み見本にも反映しています。");
}
function rGroup(items,pick,fn,id){
  const node=group("toggle");node.id=id;
  for(const [k,label] of items){
    const b=action(label,()=>fn(k));active(b,pick===k);node.append(b);
  }
  return node;
}
function rOption(id,label,checked,fn){
  const item=tag("label"),check=tag("input");
  check.type="checkbox";check.id=id;check.checked=checked;
  check.onchange=()=>run(()=>fn(check.checked));item.append(check,label);
  return item;
}
function rRange(id,title,v,start,end,apply,disabled=false){
  const text=tag("output",v+"%"),input=tag("input"),label=tag("label",title);
  input.type="range";input.min=start;input.max=end;input.value=v;input.id=id;label.htmlFor=id;
  text.setAttribute("for",id);
  input.oninput=()=>{text.textContent=input.value+"%"};
  input.onchange=()=>run(()=>{
    apply(+input.value/100);
    el(id)?.focus({preventScroll:true});
  });
  input.disabled=disabled;
  return group("rRange",label,input,text);
}
function rPreview(m){
  const img=sampleCanvas(reference.samples[m.c]);
  const ctx=img.getContext("2d");
  const path=(coords,stroke,width)=>{
    ctx.beginPath();
    for(const [i,p] of coords.entries())i?ctx.lineTo(...p):ctx.moveTo(...p);
    ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.lineCap="round";ctx.stroke();
  };
  path(rCoords(m),"#fef0cc",8);
  path(rCoords(m),"#be3d19",5);
  return img;
}
function rSource(refs,t){
  const cards=group("rRefs");
  for(const {ref,weight,value} of refs){
    const cap=tag("span",ref.c+" "+(weight<.005?"<1%":rPercent(weight)));
    const item=action("",()=>openHand(ref.c));
    item.title="「"+ref.c+"」の"+rNames[t]+"　実測 "+rVal(t,ref.traits[t])+"　換算 "+rVal(t,value)+"　手本を開く";
    item.setAttribute("aria-label",item.title);
    item.append(rPreview(ref),cap);cards.append(item);
  }
  return cards;
}
function rGeneral(panel,cfg){
  const optics=tag("details");optics.id="rTools";optics.open=rMore;
  optics.ontoggle=()=>{if(optics.isConnected)rMore=optics.open};
  optics.append(tag("summary","全字に共通する設定"));
  for(const [key,label] of [["axis","線の走り"],["brush","太さ"],["layout","配置"]]){
    optics.append(rRange("r"+key,label,Math.round(100*cfg[key]),0,150,x=>rSet(c=>c[key]=x)));
  }
  optics.append(group("checks",
    rOption("rStraight","直線を整える",cfg.straight,x=>rSet(c=>c.straight=x)),
    rOption("rRelease","折り返しを省く",cfg.release,x=>rSet(c=>c.release=x))));
  optics.append(tag("p","手本に十分な根拠があるときに適用します。省略は関係する画を手直しするまで有効です。"),
    action("全字の強さと判定を標準に戻す",()=>rSet(c=>Object.assign(c,rDesign(),{changes:c.changes})),"link"));
  panel.append(optics);
}


function rPanel(panel,row){
  const cfg=focusState().strokes;
  const {requests:list,tip,status}=row.analysis||{};
  if(!list){panel.append(tag("p","画の推定は、固定していない清音のかなで使えます。"));return}
  const tools=group("rTop",
    rOption("rOn","画を調整",cfg.on,v=>rSet(c=>c.on=v,v?"画の調整を有効にしました。":"全字の画の調整を止めました。")),
    rOption("rTrace","下図を重ねる",rTraces,v=>{rTraces=v;updateStage()}));
  panel.append(tools,rGroup([["before","初稿を見る"],["ink","仕上がりを見る"]],rLook,x=>{
    rLook=x;rRefresh();
  },"rLook"));
  if(!list.length){
    panel.append(tag("p","この組み合わせでは対応する画を見つけられませんでした。初稿をそのまま使います。"));
    rGeneral(panel,cfg);return;
  }
  const key=rKey(row),current=rIndex(row),m=list[current],id=m.id;
  const spec=cfg.changes[key]?.[id],params=spec??rDefaults();
  const title=tag("h3",m.axis?"縦に走る画":"横に走る画");
  const enabled=!!params[0];
  const save=(i,x)=>rSet(c=>{
    const data=c.changes[key]??={};
    const a=data[id]??=rDefaults();
    a[i]=x;
  });
  const switches=list.map((v,k)=>{
    const b=action(String(k+1),()=>rSelect(row,v.id));
    b.title=(v.axis?"縦":"横")+"に走る画 "+(k+1);
    active(b,v===m);return b;
  });
  panel.append(group("rTop rList",title,group("rIndex",...switches)));
  panel.append(rGroup(rSimple.map(k=>[k,rNames[k]]),rTrait,k=>{rTrait=k;rRefresh()},"rTrait"));
  const {flat,desired,guess,old,top}=m,t=rTrait;
  const target=flat&&cfg.straight&&cfg.axis>0&&!params[1]&&!params[2]?desired:guess;
  const result=rFinal(row).find(x=>x.id===id);
  const reading=(title,x)=>group("rCell",tag("dt",title),tag("dd",rVal(t,x?.[t])));
  const readout=group("rValues",reading("初稿",old),reading(target===desired?"直線化":"予測",target),reading("再計測",result?.traits));
  readout.title=["横は右下がり、縦は右傾きが正です。","中央の反りを長さに対する割合で示します。","","横は上から、縦は左からの距離です。字幅は128。","","","軸に沿った断面の太さです。字幅は128。"][t];
  panel.append(readout);
  const part=rTune[t];
  const disabled=!cfg.on||!enabled||![cfg.axis,cfg.axis,0,cfg.layout,0,0,cfg.brush][t];
  panel.append(rRange("rNudge","補正",Math.round(100*params[part]),-100,100,x=>save(part,x),disabled));
  const reset=action("この画を戻す",()=>rSet(c=>delete c.changes[key][id]),"link");
  reset.disabled=!spec;
  panel.append(group("rTop rSolo",rOption("rKeep","この画を使う",enabled,x=>save(0,+x)),reset));
  const info=status.warning?"安全のため画の変形を見送りました。":
    !cfg.on?"画の調整を全字で停止中。":status.cut?"「"+tip.ref+"」の終筆の白を読み、折り返しを短くしました。":
    !enabled?"調整から外しています。交差する画の変更は及びます。":
    status.level&&status.level<1?"接触を防ぐため、変更量を "+rPercent(status.level)+" に抑えました。":
    !result?"調整後はこの画を識別できません。":
    "予測は手直し前の目安です。"+(t===0?(m.axis?"右への傾きが正です。":"右下がりが正です。"):
      t===1?"反りは長さに対する割合です。":t===3?(m.axis?"左":"上")+"からの距離。字幅は128。":"字幅は128です。");
  const note=tag("p",info);note.id="rStatus";
  panel.append(note,group("rTop",tag("h3",rNames[t]+"の手本"),tag("small","重みの上位 "+top[t].length+" 画")),
    rSource(top[t],t));
  rGeneral(panel,cfg);
}

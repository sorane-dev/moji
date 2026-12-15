"use strict";
// The leading point is a soft extremum of the arc. On a contour with
// corners the visible peak and this control point need not coincide.
let grip=null;
const shiftValue=()=>state.edit[entryId()]?.[selected]?.shift||[0,0];
const signed=n=>n>0?"＋"+n:n<0?"−"+(-n):"0";
function refreshAim(t,on){
  const panel=$("aimPanel"),box=$("newTip");
  panel.hidden=!tipsData.aim;
  if(!tipsData.aim)return;
  const [x,y]=shiftValue();
  $("aimX").value=x;$("aimY").value=y;
  $("aimXValue").textContent=signed(x);
  $("aimYValue").textContent=signed(y);
  $("aimReset").disabled=x===0&&y===0;
  const show=panel.open;
  box.classList.toggle("adjustable",show);
  if(!show)return;
  const view=box.querySelector("svg");
  const chart=frame(bounds([t.end,t.alt],62),1.18);
  view.setAttribute("viewBox",grip?.view||chart);
  $("originalTip").querySelector("svg").setAttribute("viewBox",grip?.view||chart);
  if(!t.ok||!on)return;
  const point=pen.leading(t.base,t.kind);
  const pos=putBack([0,t.kind,t.f])(...point);
  const a=rounded(pos[0]),b=rounded(pos[1]);
  view.insertAdjacentHTML("beforeend",'<circle id="grip" cx="'+a+'" cy="'+b+'" r="10"/>'+
    '<path id="cross" d="M'+a+' '+(b-6)+'v12 M'+(a-6)+' '+b+'h12"/>');
}
function shiftTip(x,y,first){
  if(!design?.cuts.length)return;
  const id=entryId(),group=state.edit[id]||{};
  const old=group[selected]||{};
  const shift=[x,y].map(v=>clamp(Math.round(v),-48,48));
  if(shift.every((v,i)=>v===shiftValue()[i])&&!old.off)return false;
  if(first)remember();
  const next={off:false,seed:old.seed||0};
  if(shift[0]||shift[1])next.shift=shift;
  state.edit[id]={...group,[selected]:next};
  notice();sync();return true;
}
function startAim(){
  const box=$("newTip");
  $("aimPanel").ontoggle=()=>{if(design?.cuts.length)focusView()};
  $("aimReset").onclick=()=>shiftTip(0,0,true);
  for(const field of [$("aimX"),$("aimY")]){
    let started=false;
    field.oninput=()=>{
      if(shiftTip(+$("aimX").value,+$("aimY").value,!started))started=true;
    };
    field.onchange=field.onblur=()=>{started=false};
  }
  box.onpointerdown=e=>{
    if(!$("aimPanel").open||e.button!==0||grip||!design?.cuts.length)return;
    const view=box.querySelector("svg"),matrix=view.getScreenCTM();
    if(!matrix||!matrix.a||!matrix.d)return;
    e.preventDefault();
    const origin=shiftValue();
    grip={x:e.clientX,y:e.clientY,scaleX:matrix.a,scaleY:matrix.d,origin,
      id:e.pointerId,started:false,view:view.getAttribute("viewBox"),key:entryId(),index:selected};
    box.setPointerCapture(e.pointerId);
  };
  box.onpointermove=e=>{
    if(!grip||grip.id!==e.pointerId||grip.index!==selected||grip.key!==entryId())return;
    e.preventDefault();
    const dx=(e.clientX-grip.x)/grip.scaleX,dy=(e.clientY-grip.y)/grip.scaleY;
    if(shiftTip(grip.origin[0]+dx,grip.origin[1]+dy,!grip.started))grip.started=true;
  };
  box.onpointerup=box.onpointercancel=box.onlostpointercapture=e=>{
    if(!grip||grip.id!==e.pointerId)return;
    grip=null;focusView();
  };
}

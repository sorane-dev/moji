"use strict";
// Join solutions through the two local profiles of a rail. In a
// hand in which a transition is smooth, keep it smooth after scaling.
function scaleForm(book,v){
  const {sd}=scaleCache.get(book);
  const weight=[.74,1.04,1,.52,.3,.28];
  const scores=book.list.map(t=>weight.reduce((s,w,i)=>s+w*Math.abs(t[i+27]-v[i])/sd[i],0));
  const m=Math.min(...scores);
  const weights=scores.map(x=>Math.exp(-.83*(x-m)));
  const sum=weights.reduce((s,y)=>s+y,0);
  const out=Array(51).fill(0);
  for(const [j,t]of book.list.entries()){
    for(let i=0;i<51;i++)out[i]+=weights[j]/sum*t[i+35];
  }
  return out;
}
function scaleAt(stations,form){
  const traced=[],directions=[];
  const path=stations[0].slice();
  for(let j=0;j<3;j++){
    const a=stations[j],b=stations[j+1],p=form.slice(j*17,j*17+17);
    const axis=capUnit(a,b),d=vectorTo(a,b);
    if(!axis)return;
    const run=[a],ts=[];
    for(let i=1;i<=3;i++)run.push(capPlus(a,capRotate(p.slice(2*i-1,2*i+1),d)));
    run.push(b);
    for(let i=0;i<=4;i++){
      const t=capUnit([0,0],p.slice(7+2*i,9+2*i));
      if(!t)return;
      ts.push(capRotate(t,axis));
    }
    traced.push(run);directions.push(ts);
  }
  let length=0;
  const corners=[],seams=[];
  for(let j=0;j<=3;j++){
    const u=j===0?[1,0]:directions[j-1][4],v=j===3?[-1,0]:directions[j][0];
    const turn=capTurn(u,v);
    if(Math.abs(turn)<.39){
      const avg=!j?u:j===3?v:capUnit([0,0],capPlus(u,v));
      if(j)directions[j-1][4]=avg;
      if(j<3)directions[j][0]=avg;
    }else if(Math.abs(turn)>2.96)return;
    else seams.push(j);
  }
  for(let j=0;j<3;j++){
    const arr=traced[j],dirs=directions[j];
    if(seams.includes(j))corners.push([length,...arr[0]]);
    const axis=capUnit(arr[0],arr[4]);
    if(arr.every((p,k)=>Math.abs(localAxes(vectorTo(arr[0],p),axis)[1])<.19&&
        Math.abs(capTurn(axis,dirs[k]))<.025)){
      path.push(1,...arr[4]);length+=separation(arr[0],arr[4]);continue;
    }
    for(let m=0;m<4;m++){
      const p=arr[m],q=arr[m+1],t=dirs[m],w=dirs[m+1],v=vectorTo(p,q);
      const d=separation(p,q);
      if(d<.55||Math.abs(capTurn(v,t))>1.47||Math.abs(capTurn(v,w))>1.47)return;
      path.push(3,...capPlus(p,t,d/3),...capPlus(q,w,-d/3),...q);
      length+=d;
    }
  }
  if(seams.includes(3))corners.push([length,...stations[3]]);
  return {path,corners,length};
}
function scaleDraw(item,pose,form,f,placement=1,magnitude=1){
  if(Math.max(Math.abs(f[5]),Math.abs(f[7]))>.012)return;
  const [width,reach,rise,foot,frac,apex,dx]=pose;
  const w=f[3],depth=f[2];
  if(w<11||w>137||width<6||width>142||reach<27||rise<10||apex<.13||apex>.95||frac<-.75||frac>1)return;
  const ratio=clamp(w/width,.4,1.4);
  const X=depth+placement*clamp(item.x+dx-f[0]-depth,-43,43);
  const q=clamp(Math.min(magnitude*ratio**.06,(X-4)/reach),.05,1.29);
  if(q<.49)return;
  const W=reach*q,H=rise*ratio**.045*clamp(magnitude,.6,1.2);
  const Y=w/2,base=[X-foot*q,Y],tip=[X,(frac-.5)*w];
  const high=[X-W*apex,-Y-H],left=[X-W,-Y];
  if(base[0]<4||left[0]<3||H>161)return;
  const st=scaleAt([base,tip,high,left],form);
  if(!st)return;
  const size=base[0]+st.length+left[0];
  const knots=st.corners.map(([t,x,y])=>[96*(base[0]+t)/size,x,y]);
  const path=[0,Y,1,...st.path,1,0,-Y];
  return {path,knots,ordered:true,segments:3,ok:true,apex:[X,W,H]};
}
function scalePlans(lines,row,brush,extent){
  if(!brush?.serifs||brush.serifs.flat)return {};
  const ledger={},book=brush.serifs;
  for(const [idx,[layer,k,f]]of row[1].entries()){
    if(k!==0)continue;
    const i=row[0][layer][0],item=scaleSignals(lines,i);
    if(!item)continue;
    const pose=scaleAim(item,book,brush.scale),form=scaleForm(book,pose);
    const trials=[];
    for(const [x,y]of [[1,1],[.44,.92],[.12,.8]]){
      const t=scaleDraw(item,pose,form,f,0,y);
      if(t)trials.push(t);
    }
    if(trials.length)ledger[idx]=trials;
  }
  return ledger;
}

// Change the extension by changing the length of the horizontal stroke.
// The cut then moves together with its fitted tip and stays a fixed
// distance from the end, as in the measurement of printed strokes.
function scaleAdjust(lines,states,start,brush,extent){
  const changed=[];
  if(!brush?.serifs||brush.serifs.flat)return changed;
  const [wx=1,xx=.92,yy=.32]=brush.gain.slice(3);
  for(const item of scaleMap(lines)){
    const {i}=item,part=states[i],label=part.labels[0];
    if(label?.kind!==0)continue;
    const {f}=label;
    if(Math.max(Math.abs(f[5]),Math.abs(f[7]))>.012||f[3]<10||f[3]>150)continue;
    const pose=scaleAim(item,brush.serifs,brush.scale);
    const x=f[0]+f[2],y=f[1],left=lines[i][3][0][0]*1000;
    const dx=clamp((item.x+pose[6]-x)*xx,-39,48);
    const dy=clamp((item.y+pose[7]-y)*yy,-22,22);
    const dw=clamp((pose[0]/f[3]-1)*wx,-.34,1.14);
    const dwx=clamp(dx/Math.max(127,x-left),-.14,.215);
    const contour=part.rings.map(r=>ringInterval(r,0,r.curves.length));
    for(const [k,[p,q,h]] of [[1,1,1],[1,1,0],[1,.48,0],[.72,0,0],[.38,.2,0]].entries()){
      const map=(u,v)=>[u+p*dwx*(u-left)*extent,
        v+(q*dw*(v-y)+h*dy)*extent];
      if(!dwx&&!dw&&!dy)break;
      const draft=pressPart(contour.map(a=>transformArc(a,map)),i,lines[i][4]);
      if(draft.labels[0]?.kind!==0||!capClear(states,start,i,draft))continue;
      states[i]=draft;
      changed.push([i,k]);break;
    }
  }
  return changed;
}

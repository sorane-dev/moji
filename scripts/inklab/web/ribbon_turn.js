// Test for exposed white beyond a possible return, in pen coordinates.
function rCutEvidence(ink,row){
  if(row[0]!==1)return null;
  const mid=row.slice(18,51);
  const width=Array.from(row.slice(76,83)).sort((a,b)=>a-b);
  const h0=width[3];
  if(row[2]<2.75*h0||h0<2.75)return null;
  const pos=i=>row[1]+(.035+i*.93/32)*row[2];
  const meanY=pos(27.5);
  let xx=0,xy=0,yy=0;
  for(let i=24;i<32;i++){
    const d=pos(i)-meanY;
    xx+=mid[i];xy+=d*mid[i];yy+=d*d;
  }
  const tilt=xy/yy,norm=Math.hypot(tilt,1);
  if(tilt<=-.12||tilt>=1.09)return null;
  const y=row[1]+row[2],x=xx/8+tilt*(y-meanY);
  const h=h0/norm;
  const sample=(p,q)=>ink[clampValue(Math.floor(q),0,127)*128+clampValue(Math.floor(p),0,127)]/255;
  let first=0,last=0,jumps=0,line=0,den=0,total=0;
  for(let i=0;i<9;i++){
    const v=h*(i*.095-.38);
    let mass=0,prev=1;
    for(let j=0;j<36;j++){
      const u=h*(j*1.67/35-.79);
      const value=sample(x+(u*tilt+v)/norm,y+(u-v*tilt)/norm);
      if(j<4)first+=value;
      if(j>=32)last+=value;
      if(value-prev>.46)jumps++;
      mass+=value;prev=value;
    }
    const end=h*(-.79+(mass-.5)*1.67/35);
    line+=end*v;den+=v*v;total+=end;
  }
  if(first/36<.85||last/36>.12||jumps>4)return null;
  const slope=line/den,step=total/9;
  if(Math.abs(slope)>.65||Math.abs(step)>.76*h)return null;
  let sum=0,n=0;
  for(let j=0;j<128;j++){
    for(let i=0;i<128;i++){
      const a=i+.5-x,b=j+.5-y;
      const back=(a*tilt+b)/norm-step,across=(a-tilt*b)/norm;
      if(across<-.75*h&&across>-1.7*h&&back>-.77*h&&back<.28*h){
        n++;sum+=ink[j*128+i];
      }
    }
  }
  const angle=(slope-tilt)/(1+slope*tilt);
  if(n<5||sum/n>42||Math.abs(angle)>1)return null;
  return [x+step*tilt/norm,y+step/norm,angle,h,tilt];
}

function rShorten(kit,reader,c,hand,requests){
  const pair=kit.peers[c];
  if(!pair||!Object.hasOwn(hand.samples,pair.peer))return null;
  const avg=id=>reader.lookup(reader.mean,id);
  for(const turn of requests){
    if(turn.axis!==0)continue;
    const a=pair.pairs[turn.id];
    if(!a||a[1]<.52||kit.marks[a[0]][1]||hand.obs.has(a[0]))continue;
    const u=turn.old;
    if(u[5]>avg(turn.id)[5]*.94||Math.abs(u[0])>.28)continue;
    for(const stem of requests){
      const b=pair.pairs[stem.id];
      if(!b||!stem.axis||!hand.obs.has(b[0])||!kit.marks[b[0]][1])continue;
      const v=stem.old;
      if(v[5]<u[5]*1.12||Math.abs(v[4]+.5*v[5]-u[3])>1.3*Math.exp(v[6])||
         v[0]<=.11||v[0]>=1)continue;
      const source=hand.obs.get(b[0]).row;
      const cut=rCutEvidence(hand.samples[pair.peer],source);
      if(!cut)continue;
      const x=cut[0]+avg(turn.id)[4]-avg(a[0])[4],y=cut[1]+avg(turn.id)[3]-avg(a[0])[3];
      if(Math.abs(y-u[3])>1.9*cut[3]||Math.abs(x-u[4])>u[5]*.55||
         Math.abs(u[4]+.5*u[5]-x)>1.55*cut[3])continue;
      const tip=[x,y,cut[2],cut[3],cut[4],u[3],u[4],u[5],Math.exp(u[6])];
      if(b[2]&&turn.square>=.52&&requests.some(m=>m.flat&&m.axis===0&&m.old[3]<u[3])){
        const [dx,dh,begin]=b[2];
        const center=source.slice(18,51).map((g,i)=>g+dx[i]);
        const size=source.slice(51,84).map((g,i)=>g+clampValue(dh[i],-.11*g,.11*g));
        const fit=a=>kit.fit.map(row=>row.reduce((sum,w,i)=>sum+w*a[i+2],0));
        tip.push(source[1]+begin,...fit(center),...fit(size));
      }
      return {tip,turn:turn.id,stem:stem.id,ref:pair.peer,from:b[0]};
    }
  }
  return null;
}

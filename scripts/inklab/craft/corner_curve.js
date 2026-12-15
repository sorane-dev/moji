"use strict";
// The closest reference may have the wrong stroke weight. Regress how
// the shape of an entire fold changes with both widths in *this* hand.
// Leave the outer wall and top rail attached, including on extrapolation.
function bendPredict(needle,bank,prior=false){
  if(!bank)return null;
  const {role,bunch}=bank;
  if(!role)return [0,0];
  const design=([u,v,t,d,h])=>[Math.log(u),Math.log(v),t,d,h];
  const p=design(needle);
  const rows=bunch.map(({pose,draw})=>{
    const x=design(pose);
    const [du,dv,dt,d,h]=p.map((v,i)=>v-x[i]);
    const w=clamp(du,-.78,.67),q=clamp(dv,-.78,.67);
    const z=Math.abs(w)+Math.abs(q)+1.4*Math.abs(dt)+.36*Math.abs(d)+.17*Math.abs(h);
    return {x,draw,weight:Math.exp(-2.4*z),a:Math.exp(.69*w+.12*q),b:Math.exp(.24*w+.55*q)};
  });
  function normalize(){
    const total=rows.reduce((s,r)=>s+r.weight,0);
    if(!(total>.0001))return false;
    for(const r of rows)r.weight/=total;
    return true;
  }
  if(!normalize())return null;
  if(!prior){
    const mu=p.map((_,j)=>rows.reduce((s,r)=>s+r.weight*r.x[j],0));
    const x=rows.map(r=>r.x.map((v,j)=>v-mu[j]));
    const mat=mu.map((m,i)=>[...mu.map((_,j)=>x.reduce((s,a,k)=>s+a[i]*a[j]*rows[k].weight,0)),p[i]-m]);
    for(let j=0;j<5;j++)mat[j][j]+=[1,1,1.5,5,8][j]*.035**2;
    craftSolve(mat);
    rows.forEach((r,k)=>r.weight*=clamp(x[k].reduce((s,v,i)=>s+v*mat[i][5],1),-1,7));
    if(!normalize())return null;
  }
  const nodes=Array.from({length:role*9},(_,i)=>{
    let x=0,y=0,u=0,v=0;
    for(const r of rows){
      x+=r.weight*r.draw[i*4]*r.a;y+=r.weight*r.draw[i*4+1]*r.b;
      u+=r.weight*r.draw[i*4+2];v+=r.weight*r.draw[i*4+3];
    }
    const d=Math.max(.05,Math.hypot(u,v));
    return [x,y,u/d,v/d];
  });
  return nodes;
}
function bendDraw(nodes,scale=1){
  if(nodes[0]===0)return [0,0];
  const begin=v=>[v[0]*scale,v[1]*scale];
  const path=begin(nodes[0]);
  if(path[1]<8||path[1]>198||nodes.at(-1)[0]*scale> -9)return null;
  for(let i=0;i<nodes.length;i+=9){
    const run=nodes.slice(i,i+9);
    const a=begin(run[0]),b=begin(run[8]),v=capUnit(a,b);
    if(!v)return null;
    const flat=run.every(p=>Math.abs(localAxes(vectorTo(a,begin(p)),v)[1])<.42);
    if(flat){path.push(1,...b);continue}
    for(let j=0;j<8;j++){
      const r=run[j],s=run[j+1],a=begin(r),b=begin(s),d=separation(a,b);
      if(d<.32||Math.max(Math.abs(capTurn(vectorTo(a,b),r.slice(2))),
                        Math.abs(capTurn(vectorTo(a,b),s.slice(2))))>1.53)return null;
      const h=d/3;
      path.push(3,...capPlus(a,r.slice(2),h),...capPlus(b,s.slice(2),-h),...b);
    }
  }
  return path;
}

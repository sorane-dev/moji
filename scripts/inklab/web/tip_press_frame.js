"use strict";
// Register the *finished* letter, using whole-unit translations whenever
// possible. In particular do not flatten a hook against the em boundary.
// The unplaced curves and handle coordinates stay in the editing frame.
function printBounds(paths){
  const box=[Infinity,Infinity,-Infinity,-Infinity];
  for(const p of paths){
    const v=contactOutline(p,false,.16);
    box[0]=Math.min(box[0],v.ax);box[1]=Math.min(box[1],v.ay);
    box[2]=Math.max(box[2],v.bx);box[3]=Math.max(box[3],v.by);
  }
  return box;
}
function printTransform(path,[scale,x,y]){
  return transformArc(path,(u,v)=>[u*scale+x,v*scale+y]);
}
function printPlacement(paths,strokes){
  const box=printBounds(paths),size=Math.max(box[2]-box[0],box[3]-box[1]);
  // Leave at least .009 em on either side, including discrete rounding.
  function translate(s,k){
    const first=Math.ceil(10-box[k]*s),last=Math.floor(990-box[k+2]*s);
    return clamp(Math.round(500*(1-s)),first,last);
  }
  if(size<=979)return [1,translate(1,0),translate(1,1)];
  // A similarity leaves continuous intersections intact, but rounding
  // its control points to integer font units can disturb a near-tangency.
  const groups=new Map();
  for(const [j,k] of strokes.entries()){
    if(!groups.has(k))groups.set(k,[]);
    groups.get(k).push(j);
  }
  const before=paths.map(p=>contactOutline(p,true)),pairs=[];
  function level(all,u,v){
    let touch=-10;
    for(const i of u)for(const j of v){
      const a=all[i],b=all[j];
      if(gapBound(a,b)>=10)continue;
      let area=contactLevel(a,b);
      if(Math.abs(area-.25)<.035){
        a.precise??=contactOutline(a.path,false,.0000004);
        b.precise??=contactOutline(b.path,false,.0000004);
        area=contactArea(a.precise,b.precise);
      }
      touch=Math.max(touch,area);
    }
    return touch;
  }
  for(const [m,u] of groups)for(const [n,v] of groups){
    if(n>=m||u.every(i=>v.every(j=>gapBound(before[i],before[j])>4)))continue;
    pairs.push([u,v,level(before,u,v)]);
  }
  // Keep away from the numerical threshold when alternatives permit it.
  let fallback=null;
  for(let trial=0;trial<176;trial++){
    const s=(978-Math.floor(trial/22)*1.65)/size;
    const shift=[s,translate(s,0)+(trial*.754877666%1),translate(s,1)+(trial*.569840291%1)];
    const grid=paths.map(p=>contactOutline(printTransform(p,shift),true));
    let stable=true;
    const valid=pairs.every(([u,v,l])=>{
      const t=level(grid,u,v);
      if((l>.25)!==(t>.25)||Math.abs(t-.25)<.003)return false;
      if(Math.abs(t-.25)<.018)stable=false;
      if(l>3&&t<1)return false;
      return l>=-2||t<=.35*l;
    });
    if(valid&&stable)return shift;
    if(valid&&!fallback)fallback=shift;
  }
  if(fallback)return fallback;
  const s=978/size;
  return [s,translate(s,0),translate(s,1),1];
}
function setPrintFrame(plan,enable=()=>true){
  const paths=strokePaths(plan,enable);
  plan.placement=printPlacement(paths,plan.parts.map(t=>t.stroke));
  return plan;
}
function inFrame(plan,path){
  return plan.placement?printTransform(path,plan.placement):path;
}
function placedPaths(plan,enable){
  return strokePaths(plan,enable).map(p=>inFrame(plan,p));
}
function frameCaption(plan){
  if(!plan.placement)return "";
  const [scale,x,y,flag]=plan.placement;
  if(flag)return "　字面を調整。整数化した画の接触をご確認ください。";
  if(scale!==1)return "　字面を"+(scale*100).toFixed(1)+"%に縮小";
  return x||y?"　字面を移動":"";
}

"use strict";
// 64-pixel proof at 8 vertical samples per row. Integrate non-zero
// winding exactly along each scan line, including counters and overlaps.
function pressProof(rings){
  const mask=new Float64Array(4096),slices=Array.from({length:512},()=>[]);
  const unit=64/1000;
  for(const ring of rings){
    const pts=ring.points;
    for(let i=0;i<pts.length;i++){
      const a=pts[i],b=pts[(i+1)%pts.length];
      let x=unit*a[0],y=8*unit*a[1],u=unit*b[0],v=8*unit*b[1];
      const sign=v>y?1:-1;
      if(v<y){[x,u]=[u,x];[y,v]=[v,y]}
      const lo=Math.max(0,Math.ceil(y-.5)),hi=Math.min(512,Math.ceil(v-.5));
      for(let j=lo;j<hi;j++)slices[j].push([x+(u-x)*(j+.5-y)/(v-y),sign]);
    }
  }
  for(let i=0;i<slices.length;i++){
    let count=0,left=0;
    for(const [x,sign] of slices[i].sort((a,b)=>a[0]-b[0])){
      if(count){
        for(let j=Math.max(0,Math.floor(left));j<Math.min(64,x);j++)
          mask[(i>>3)*64+j]+=(Math.min(x,j+1)-Math.max(j,left))*.125;
      }
      left=x;count+=sign;
    }
  }
  return mask;
}
function measureCard(core,index){
  const a=[];
  for(const c of "一三川井口日中土大山青春海朝語機"){
    const rings=readFace(core,c,index);
    if(!rings.length)return null;
    a.push(pressProof(rings));
  }
  const width=(id,lo,hi,v)=>{
    const entries=[];
    for(let j=lo;j<hi;j++){
      let total=0;
      for(let k=0;k<64;k++)total+=a[id][v?j*64+k:k*64+j];
      entries.push(total);
    }
    entries.sort((x,y)=>x-y);
    return .5*(entries[entries.length>>1]+entries[(entries.length-1)>>1]);
  };
  const v=width(2,14,44,true)/3*.65+width(4,17,44,true)/2*.35;
  const h=width(0,14,45,false)*.25+width(1,16,45,false)/3*.75;
  const mass=(lo,hi)=>a.slice(lo,hi).reduce((s,x)=>s+x.reduce((r,q)=>r+q,0),0)/(4096*(hi-lo));
  const card=[v,h,mass(0,3),mass(3,10),mass(10,16)].map(t=>+t.toFixed(7));
  return card.every((x,i)=>Number.isFinite(x)&&x>0&&x<=(i<2?30:1))?card:null;
}

// A small CPU renderer for a moving, spatially varying Gaussian.
// Widths and coordinates use 128 units to the em. This is an editable
// numerical proof. The exported font also goes through curve fitting.
function checkedLaw(obj){
  const {schema,knots,source,weight}=obj||{};
  if(schema!=='inklab-pen-1'||!Array.isArray(knots)||!knots.length||knots.length>42||
    !['hand','input','kanjivg','tomoe'].includes(source)||!Number.isFinite(weight)||Math.abs(weight)>1||
    !knots.every(p=>Array.isArray(p)&&p.length===20&&p.every(t=>Array.isArray(t)&&t.length===4&&
      t.every((n,i)=>Number.isFinite(n)&&(i<2?Math.abs(n)<=360:n>=.08&&n<=40))))){
    throw new Error('筆の形式を確認してください。1画20点の *-law.json を開けます。');
  }
  return {schema,knots,source,weight,units:128,fields:['x','y','sigma_x','sigma_y'],
      smooth:obj.smooth!==false,notice:data.notices[source]};
}
const bound=(x,a,b)=>Math.min(Math.max(x,a),b);
const span=(a,b)=>Math.hypot((a[0]-b[0])/Math.min(a[2],b[2]),(a[1]-b[1])/Math.min(a[3],b[3]));
function quadrature(knots,law){
  const floor=.84+.23*law.weight;
  const p=law.smooth?knots.map(k=>k.map((v,j)=>j<2?v:Math.max(v,floor))):knots;
  const dv=p.map((k,i)=>k.map((_,j)=>i===0?p[1][j]-p[0][j]:
     i===19?p[19][j]-p[18][j]:(p[i+1][j]-p[i-1][j])/2));
  const curve=[];
  if(law.smooth){
    for(let i=0;i<19;i++)for(let m=0;m<4;m++){
      const t=m*.25;
      curve.push(p[i].map((x,j)=>{
        const dx=p[i+1][j]-x;
        const q=x+t*dx+.78*t*(1-t)*((1-t)*(dv[i][j]-dx)-t*(dv[i+1][j]-dx));
        return j<2?q:Math.max(floor,q);
      }));
    }
    curve.push(p[19]);
  }else curve.push(...p);
  let ratio=1;
  for(let i=1;i<curve.length;i++)ratio=Math.max(ratio,span(curve[i],curve[i-1])/1.3);
  const k=law.smooth?([1,2,3,5,8,12,18,25,32].find(v=>v>=ratio)||32):6;
  const out=[];
  for(let j=1;j<curve.length;j++)for(let t=0;t<k;t++){
    out.push(curve[j-1].map((x,i)=>x+t*(curve[j][i]-x)/k));
  }
  out.push(curve.at(-1));return out;
}
function fillLaw(canvas,law,which=-1){
  const n=canvas.width,g=canvas.getContext('2d'),scale=n/128;
  const buffer=new Float32Array(n*n),h=new Float32Array(n);
  for(const [i,row] of law.knots.entries()){
    if(which>=0&&which!==i)continue;
    const u=quadrature(row,law);
    for(let j=0;j<u.length;j++){
      const [x,y,a,b]=u[j],x0=x*scale-.5,y0=y*scale-.5;
      const d=v=>Math.hypot((v[0]-x)/a,(v[1]-y)/b);
      const ds=((j?d(u[j-1]):0)+(j+1<u.length?d(u[j+1]):0))*.5;
      const mass=(ds+(j===0||j===u.length-1?1.19:0))/Math.sqrt(2*Math.PI);
      const rx=scale*a,ry=scale*b;
      const minX=Math.max(0,Math.floor(x0-rx*4.5)),maxX=Math.min(n,Math.ceil(x0+rx*4.5)+1);
      const minY=Math.max(0,Math.floor(y0-ry*4.5)),maxY=Math.min(n,Math.ceil(y0+ry*4.5)+1);
      for(let v=minX;v<maxX;v++)h[v]=mass*Math.exp(-.5*((v-x0)/rx)**2);
      for(let w=minY;w<maxY;w++){
        const c=Math.exp(-.5*((w-y0)/ry)**2);
        for(let v=minX;v<maxX;v++)buffer[w*n+v]+=h[v]*c;
      }
    }
  }
  const img=g.createImageData(n,n);
  for(let i=0;i<n*n;i++){
    const l=255-bound(((buffer[i]-.47)*3.7*scale+.5)*255,0,255);
    img.data[i*4]=img.data[i*4+1]=img.data[i*4+2]=l;img.data[i*4+3]=255;
  }
  g.putImageData(img,0,0);
}
function interpolateKnot(row,offset,extent,change,updateWidths=false){
  row.forEach((k,i)=>{
    const factor=extent===0?Number(i===offset):extent===20?1:Math.exp(-.5*((i-offset)/extent)**2);
    if(updateWidths){
      k[2]=bound(k[2]+change[0]*factor,.2,16);
      k[3]=bound(k[3]+change[1]*factor,.2,16);
    }else{
      k[0]=bound(k[0]+change[0]*factor,-8,136);
      k[1]=bound(k[1]+change[1]*factor,-8,136);
    }
  });
}

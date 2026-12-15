/* Packed unit lower triangular factor and positive diagonal of the
   unconstrained energy. The renderer does not need any fitted parameters. */
const InkSolve=(()=>{
  const f=n=>new Float64Array(n),int=n=>new Int32Array(n);
  const bytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer;
  const decode=(s,which=Float64Array)=>new which(bytes(s));
  const integer=s=>decode(s,Int32Array);
  const matrix=a=>({p:integer(a[0]),j:integer(a[1]),v:decode(a[2])});
  async function unpack(row){
    if(!row.bytes)return null;
    const blob=await WeightFont.decode(row);
    const z={split:blob.split,info:row.info,take:row.take};
    for(const key of ["x","d","raw","r","b","w"])z[key]=decode(blob[key]);
    for(const key of ["order","next","groups","parts","raster"])z[key]=integer(blob[key]);
    for(const key of ["l","width","a"])z[key]=matrix(blob[key]);
    if(z.order.length!==z.d.length||z.split+z.r.length+z.info.contacts.length!==z.w.length)throw Error("組版データの長さが違います。");
    return z;
  }
  function inverse(z,r,out,work){
    const {order,d,l}=z,{j,p,v}=l,n=d.length;
    for(let i=0;i<n;i++)work[order[i]]=r[i];
    for(let i=0;i<n;i++){
      let a=work[i];
      for(let h=p[i],b=p[i+1];h<b;h++)a-=work[j[h]]*v[h];
      work[i]=a;
    }
    for(let i=0;i<n;i++)work[i]/=d[i];
    for(let i=n-1;i>=0;i--){
      const a=work[i];
      for(let h=p[i],b=p[i+1];h<b;h++)work[j[h]]-=a*v[h];
    }
    for(let i=0;i<n;i++)out[i]=work[order[i]];
  }
  function calc(a,h,x){
    let r=0;
    for(let j=a.p[h],m=a.p[h+1];j<m;j++)r+=a.v[j]*x[a.j[j]];
    return r;
  }
  function add(a,h,y,g){
    for(let j=a.p[h],m=a.p[h+1];j<m;j++)y[a.j[j]]+=a.v[j]*g;
  }
  function dot(a,b){
    let r=0;
    for(let i=0;i<a.length;i++)r+=a[i]*b[i];
    return r;
  }
  // Solve on the active observations with Woodbury's identity. The smaller
  // residual equation is I + sqrt(W) A H^-1 A^t sqrt(W).
  function refine(z,base,ids,w,b){
    const m=ids.length,n=base.length,r=f(m),v=f(m),s=f(m),y=f(m),g=f(m);
    const rhs=f(n),tmp=f(n),work=f(n);
    for(let i=0;i<m;i++){
      const j=ids[i];
      g[i]=Math.sqrt(Math.abs(w[j]));
      v[i]=r[i]=-g[i]*(calc(z.a,j,base)+b[j]);
    }
    function back(t){
      rhs.fill(0);
      for(let i=0;i<m;i++)add(z.a,ids[i],rhs,g[i]*t[i]);
      inverse(z,rhs,tmp,work);
    }
    let rr=dot(r,r),eps=1e-23*(1+rr),iter=0;
    for(;iter<500&&rr>eps;iter++){
      back(v);
      for(let i=0;i<m;i++)s[i]=v[i]+g[i]*calc(z.a,ids[i],tmp);
      const alpha=rr/dot(v,s);
      for(let i=0;i<m;i++){y[i]+=v[i]*alpha;r[i]-=s[i]*alpha}
      const next=dot(r,r),ratio=next/rr;
      for(let i=0;i<m;i++)v[i]=v[i]*ratio+r[i];
      rr=next;
    }
    if(!Number.isFinite(rr)||rr>eps*1e6)throw Error("調整が収束しませんでした。変更量を小さくしてください。");
    back(y);
    for(let i=0;i<n;i++)tmp[i]+=base[i];
    return {x:tmp,iter};
  }
  function nearest(v){
    // Same nearest-even tie convention used by np.rint.
    const a=Math.floor(v);
    return v-a===.5?(a%2===0?a:a+1):Math.round(v);
  }
  function signed(z,raw){
    const {groups,x,next}=z,n=next.length;
    const out=f(x.length),label=int(n),count=int(n),target=f(n),pool=f(n),bad=int(n);
    for(let j=0;j<2;j++){
      for(let i=0;i<n;i++){
        const k=2*i+j;label[i]=groups[k];target[i]=x[k]*.86+raw[k];
      }
      for(let t=0;t<=n;t++){
        count.fill(0);pool.fill(0);
        for(let i=0;i<n;i++){count[label[i]]++;pool[label[i]]+=target[i]}
        for(let i=0;i<n;i++)if(count[i])pool[i]/=count[i];
        let k=0;
        for(let i=0;i<n;i++){
          const h=next[i];
          if((pool[label[h]]-pool[label[i]])*(x[2*h+j]-x[2*i+j])<0)bad[k++]=i;
        }
        if(!k)break;
        for(let i=0;i<k;i++){
          const h=label[next[bad[i]]],v=label[bad[i]];
          if(h===v)continue;
          for(let e=0;e<n;e++)if(label[e]===h)label[e]=v;
        }
        if(t===n)throw Error("点の順序を保てませんでした。");
      }
      for(let i=0;i<n;i++){
        const k=2*i+j;
        out[k]=x[k]+(pool[label[i]]-x[k]*.86);
      }
    }
    return out;
  }
  function solve(z,edits={}){
    const b=z.b.slice(),w=z.w.slice(),d=z.raw.length;
    const base=z.raw.slice(),v=f(d),work=f(d);
    for(const [k,value] of Object.entries(edits.bands||{})){
      if(!Number.isFinite(value)||Math.abs(value)>3||!z.info.bands[k])throw Error("線幅の指定が無効です。");
      add(z.width,+k,v,value);
    }
    inverse(z,v,work,f(d));
    for(let i=0;i<d;i++)base[i]+=work[i];
    const same=[],limit=z.split+z.r.length;
    for(const [k,value] of Object.entries(edits.contacts||{})){
      const q=z.info.contacts[k];
      if(!q||![1,-1,0].includes(value))throw Error("接触の指定が無効です。");
      if(!value)continue;
      for(let i=0;i<z.parts.length;i++){
        if(z.parts[i]!==+k)continue;
        const j=i+z.split;
        w[j]=value>0?0:16;
        if(value<0)b[j]=z.r[i]-Math.min(2.4,.94*z.r[i]+1.15);
      }
      if(value>0){const i=q.index,j=z.split+i;w[j]=-72;b[j]=z.r[i]+.64;w[limit+(+k)]=18;same.push(limit+(+k))}
    }
    const raw=same.length?refine(z,base,same,w,b).x:base.slice();
    let steps=0;
    for(let round=0;round<3;round++){
      const active=[];
      for(let i=0;i<limit;i++)if(w[i]&&w[i]*(calc(z.a,i,raw)+b[i])<0)active.push(i);
      if(!active.length)break;
      active.push(...same);
      const next=refine(z,base,active,w,b);
      steps+=next.iter;
      for(let i=0;i<d;i++)raw[i]=.15*raw[i]+.85*next.x[i];
    }
    const x=signed(z,raw),points=[];
    for(const i of z.take)points.push(nearest(x[2*i]/.128),nearest(x[2*i+1]/.128));
    if(!points.every(Number.isFinite))throw Error("字形の座標が無効です。");
    return {points,x,steps};
  }
  return {unpack,solve};
})();

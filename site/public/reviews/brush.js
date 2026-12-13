// Same round nib, sample spacing and alpha union as moji-kage-engine/brush.rs.
// Preview only. The database stores control points, never client scores.
const distance = (a,b) => Math.hypot(a.x-b.x,a.y-b.y);
export function sample(a,c,t) {
  const u = 1-t;
  const coord = k => u*u*u*a[k]+3*t*u*u*c.c1[k]+3*t*t*u*c.c2[k]+t*t*t*c.end[k];
  return {x:coord("x"),y:coord("y")};
}
export function raster(brush, size=256) {
  const ink = new Uint8ClampedArray(size*size);
  const scale = size/200;
  for (const p of brush.paths) {
    let a = p.start, r = p.radius;
    for (const c of p.curves) {
      const n = Math.max(8,Math.ceil((distance(a,c.c1)+distance(c.c1,c.c2)+distance(c.c2,c.end))*scale*2));
      for (let j=0;j<=n;j++) {
        const t=j/n, q=sample(a,c,t);
        const [lo,hi,u]=t<.5 ? [r,c.mid_radius,2*t] : [c.mid_radius,c.end_radius,2*t-1];
        const w=(lo+(hi-lo)*u*u*(3-2*u))*scale+.5;
        const x=q.x*scale-.5, y=q.y*scale-.5;
        for (let i=Math.max(0,Math.floor(y-w));i<=Math.min(size-1,y+w);i++) {
          const dy=(i-y)**2;
          for (let k=Math.max(0,Math.floor(x-w));k<=Math.min(size-1,x+w);k++) {
            const alpha=Math.round(255*(w-Math.sqrt((k-x)**2+dy)));
            if (alpha>ink[i*size+k]) ink[i*size+k]=alpha;
          }
        }
      }
      a=c.end;
      r=c.end_radius;
    }
  }
  return ink;
}

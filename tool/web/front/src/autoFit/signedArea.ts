import {Vector3} from 'three';

//#GPT: the body and local skin pass use the same quadratic minimum
// over the full slider interval, including times between sampled frames.
export function signedArea(rest:Vector3[],d:Vector3[],tri:Uint32Array,height:number,mask:Float32Array) {
  const normal=new Vector3(),u=new Vector3(),v=new Vector3(),tmp=new Vector3();
  const a=new Vector3(),b=new Vector3();
  const g0=new Vector3(),g1=new Vector3(),g2=new Vector3();
  return function scan(limit:number,project=false,margin=.04) {
    mask.fill(0);
    let count=0;
    for(let i=0;i<tri.length;i+=3) {
      const o=tri[i],l=tri[i+1],r=tri[i+2];
      normal.crossVectors(a.subVectors(rest[l],rest[o]),b.subVectors(rest[r],rest[o]));
      const area=normal.lengthSq();
      if(area<1e-21*height**4) continue;
      u.subVectors(d[l],d[o]);v.subVectors(d[r],d[o]);
      const c1=(tmp.crossVectors(a,v).dot(normal)+tmp.crossVectors(u,b).dot(normal))/area;
      const c2=tmp.crossVectors(u,v).dot(normal)/area;
      const t=c2>0?Math.max(0,Math.min(1,-c1/(2*c2))):1;
      if(Math.min(1+c1+c2,1+t*(c1+t*c2))>=limit) continue;
      mask[o]=mask[l]=mask[r]=1;count++;
      if(project && t>0) {
        // Project the three offsets onto the signed-area constraint at the
        // worst time. The gradients sum to zero, preserving the centroid.
        g1.crossVectors(b.addScaledVector(v,t),normal);
        g2.crossVectors(normal,a.addScaledVector(u,t));
        g0.addVectors(g1,g2).negate();
        const norm=g0.lengthSq()+g1.lengthSq()+g2.lengthSq();
        if(norm<1e-32*height**6) continue;
        const step=(limit+margin-1-t*(c1+t*c2))*area/(norm*t);
        d[o].addScaledVector(g0,step);
        d[l].addScaledVector(g1,step);
        d[r].addScaledVector(g2,step);
      }
    }
    return count;
  }
}

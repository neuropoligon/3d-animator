import {Vector3,type Matrix4} from 'three';

export type Point={ids:number[];rest:Vector3;end:Vector3;w:number[];base:number[];fixed:boolean};
export type Edge={a:number;b:number};
export type Sample={offset:Vector3[][];length:Float64Array;shape:'rest'|'end'};

//#GPT: precompute the change from palm-only skinning for each influence.
// Offsets are relative to the vertex, so weights form a convex combination.
export function sample(points:Point[],edges:Edge[],matrices:Matrix4[],shape:'rest'|'end'):Sample {
  return {
    shape,offset:points.map(p=>[new Vector3(),...matrices.map(m=>p[shape].clone().applyMatrix4(m).sub(p[shape]))]),
    length:Float64Array.from(edges,({a,b})=>points[a][shape].distanceTo(points[b][shape]))
  };
}

function moveWeights(w:number[],grad:number[],scale:number) {
  // Project onto the non-negative simplex. Redistribute any overshoot
  // equally among the remaining influences instead of scaling a dominant bone.
  for(let i=0;i<w.length;i++) w[i]+=scale*grad[i];
  let threshold=0;
  for(let k=0;k<w.length;k++) {
    let n=0,sum=0;
    for(const v of w) if(v>threshold) {sum+=v;n++;}
    if(!n) break;
    const t=(sum-1)/n;
    if(t<=threshold+1e-10) break;
    threshold=t;
  }
  for(let i=0;i<w.length;i++) w[i]=Math.max(0,w[i]-threshold);
}

//#GPT: use edge constraints from all sampled clips, instead of flattening
// finger motion or changing the clip. Project the gradient onto sum(w)=1.
export function solve(points:Point[],edges:Edge[],samples:Sample[],mixed=false) {
  const v=new Vector3(),ga:number[]=[],gb:number[]=[];
  function gradient(p:Point,offset:Vector3[],sign:number,out:number[]) {
    if(p.fixed) return 0;
    let norm=0,mean=0;
    for(let i=0;i<p.w.length;i++) out[i]=sign*v.dot(offset[i]);
    for(let k=0;k<p.w.length;k++) {
      let n=0,sum=0;
      for(let i=0;i<p.w.length;i++) if(p.w[i]>1e-7 || !k || out[i]>mean) {sum+=out[i];n++;}
      if(!n) break;
      mean=sum/n;
    }
    for(let i=0;i<p.w.length;i++) {
      out[i]=p.w[i]<1e-7?Math.max(0,out[i]-mean):out[i]-mean;
      norm+=out[i]*out[i];
    }
    return norm;
  }
  // Bound differential motion too. Two ends may form a correctly sized
  // edge after a bend while exchanging places across the fold.
  const diff=new Vector3();
  if(!samples.length) return;
  // Skip healthy chains. Revert if an unsupported pose makes the worst
  // stretch larger than on the original skin.
  function posed(x:Point,y:Point,a:Vector3[],b:Vector3[]) {
    for(let i=mixed?0:1;i<x.w.length;i++) v.addScaledVector(a[i],x.w[i]).addScaledVector(b[i],-y.w[i]);
  }
  function peak() {
    let max=1;
    for(const {offset,length,shape} of samples) {
      for(let j=0;j<edges.length;j++) {
        const {a,b}=edges[j],x=points[a],y=points[b],l=length[j];
        if(l<1e-8) continue;
        v.subVectors(x[shape],y[shape]);
        posed(x,y,offset[a],offset[b]);
        max=Math.max(max,v.length()/l);
      }
    }
    return max;
  }
  const initial=peak();
  if(initial<1.6) return;
  for(let pass=0;pass<60;pass++) {
    let count=0;
    // Large jumps in individual channels can cancel each other at one
    // tested angle and pinch the skin at the next. Bound those gradients
    // along actual mesh edges, never between adjacent fingers in space.
    if(!mixed && pass<50) for(const {a,b} of edges) {
      const x=points[a],y=points[b];
      let jump=0;
      for(let j=0;j<x.w.length;j++) jump=Math.max(jump,Math.abs(x.w[j]-y.w[j]));
      if(jump<=.115) continue;
      const t=.42*(1-.115/jump);
      for(let j=0;j<x.w.length;j++) {
        const f=(y.w[j]-x.w[j])*t;
        if(!x.fixed) x.w[j]+=f;
        if(!y.fixed) y.w[j]-=f;
      }
    }
    for(const {offset,length,shape} of samples) {
      for(let j=0;j<edges.length;j++) {
        const k=pass%2?edges.length-1-j:j;
        const {a,b}=edges[k],x=points[a],y=points[b],l=length[k];
        if(l<1e-8) continue;
        v.subVectors(x[shape],y[shape]);
        posed(x,y,offset[a],offset[b]);
        const ratio=v.lengthSq()/(l*l);
        let goal=ratio>1 ? 1.26 : .68;
        if(ratio<1.27**2 && ratio>(pass<42 ? .67 : .57)**2) {
          if(mixed || pass>=42) continue;
          diff.set(0,0,0);
          for(let i=1;i<x.w.length;i++) {
            const h=(x.w[i]-y.w[i])*.5;
            diff.addScaledVector(offset[a][i],h).addScaledVector(offset[b][i],h);
          }
          if(diff.lengthSq()<.61**2*l*l) continue;
          v.copy(diff);goal=.60;
        }
        const len=v.length();
        if(!len) continue;
        v.divideScalar(len);
        const sign=len>goal*l?-1:1;
        const norm=gradient(x,offset[a],sign,ga)+gradient(y,offset[b],-sign,gb);
        if(norm<1e-16) continue;
        const step=Math.min(.035/Math.sqrt(norm),.75*Math.abs(goal*l-len)/norm);
        if(!x.fixed) moveWeights(x.w,ga,step);
        if(!y.fixed) moveWeights(y.w,gb,step);
        count++;
      }
    }
    if(!count) break;
  }
  if(!(peak()<initial)) for(const p of points) p.w=p.base.slice();
}

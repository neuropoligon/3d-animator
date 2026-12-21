import {Matrix4,Quaternion,Vector3} from 'three';
import type {Glb,Part} from './glb';
import {solve,type Edge,type Point,type Sample} from './fingerStrain';

//#GPT: web vertices can be driven by two adjacent chains. Evaluate the
// actual four influences at each endpoint and keep the palm as boundary.
export function refineDigits(g:Glb,part:Part,end:Float32Array,shift:Map<number,Vector3>) {
  const {doc}=g;
  const attr=doc.meshes[part.mesh].primitives[part.part].attributes;
  if(attr.WEIGHTS_0===undefined) return 0;
  const bones:number[]=doc.skins[0].joints;
  const ids=new Uint16Array(g.components(attr.JOINTS_0)),weights=g.components(attr.WEIGHTS_0);
  const digit=(id:number)=>doc.nodes[id]?.extras?.sf3dDigit;
  const all=bones.filter(digit);
  const palms=new Set(all.map(j=>g.parent[j]).filter(j=>!digit(j)));
  const points:Point[]=[],palette:number[][]=[],weld=new Map<string,number>(),map=new Int32Array(ids.length/4).fill(-1);
  for(let i=0;i<ids.length;i+=4) {
    const row:number[]=[],w:number[]=[];
    for(let k=i;k<i+4;k++) if(weights[k]) {
      row.push(bones[ids[k]]);w.push(weights[k]);
    }
    if(!row.length) continue;
    const boundary=row.some(id=>!digit(id) && !palms.has(id));
    if(boundary && !row.some(id=>palms.has(id))) continue;
    const rest=new Vector3().fromArray(part.points,i/4*3),key=rest.toArray().join();
    let j=weld.get(key);
    if(j===undefined) {
      j=points.length;weld.set(key,j);
      const fixed=boundary || !row.some(digit);
      // A pure tip may borrow its parent, never a bone of another finger.
      for(const id of row.slice()) {
        const parent=g.parent[id];
        if(row.length<4 && digit(id) && !row.includes(parent)) {row.push(parent);w.push(0);}
      }
      while(row.length<4) {row.push(row[0]);w.push(0);}
      palette.push(row);
      points.push({rest,end:new Vector3().fromArray(end,i/4*3).applyMatrix4(part.matrix),ids:[],fixed,w,base:w.slice()});
    }
    points[j].ids.push(i);map[i/4]=j;
  }
  const edges:Edge[]=[],seen=new Set<number>();
  for(let i=0;i<part.indices.length;i++) {
    const a=map[part.indices[i]],b=map[part.indices[i%3===2?i-2:i+1]];
    if(a<0 || b<0 || a===b || (points[a].fixed && points[b].fixed)) continue;
    const key=Math.min(a,b)*points.length+Math.max(a,b);
    if(!seen.has(key)) {seen.add(key);edges.push({a,b});}
  }
  if(!edges.length) return 0;
  const frames:Sample[]=[];
  const base=(id:number)=>new Quaternion().setFromRotationMatrix(new Matrix4().extractRotation(g.world[id]));
  for(const clip of doc.animations??[]) {
    const curves=new Map<number,Float32Array>();
    for(const c of clip.channels) if(digit(c.target.node) && c.target.path==='rotation') {
      const s=clip.samplers[c.sampler],out=doc.accessors[s.output];
      if(out.componentType===5126 && !out.sparse && s.interpolation!=='CUBICSPLINE') curves.set(c.target.node,g.read(s.output,4));
    }
    if(!curves.size || frames.length>=22) continue;
    const tests=clip.extras?.sf3dPose?[.33,.5]:[0,.45,.84];
    for(const t of tests) for(const shape of ['rest','end'] as const) {
      const matrices=new Map<number,Matrix4>();
      function joint(id:number):Matrix4 {
        if(!digit(id)) return new Matrix4();
        if(matrices.has(id)) return matrices.get(id)!;
        const parent=g.parent[id],q=curves.get(id);
        const turn=q?base(parent).multiply(new Quaternion().fromArray(q,4*Math.round(t*(q.length/4-1)))).multiply(base(id).invert()).normalize():new Quaternion();
        const c=new Vector3().setFromMatrixPosition(g.world[id]);
        if(shape==='end') c.add(shift.get(id)!);
        const transform=joint(parent).clone().multiply(new Matrix4().makeRotationFromQuaternion(turn)
          .setPosition(c.clone().sub(c.clone().applyQuaternion(turn))));
        matrices.set(id,transform);return transform;
      }
      for(const j of all) joint(j);
      const offset=points.map((p,i)=>palette[i].map(j=>digit(j)?
        p[shape].clone().applyMatrix4(matrices.get(j)!).sub(p[shape]):new Vector3()));
      frames.push({shape,offset,length:Float64Array.from(edges,e=>points[e.a][shape].distanceTo(points[e.b][shape]))});
    }
  }
  solve(points,edges,frames,true);
  let count=0;
  for(const [i,p] of points.entries()) {
    if(p.fixed || p.w.every((w,k)=>Math.abs(w-p.base[k])<1e-6)) continue;
    const merged=new Map<number,number>();
    palette[i].forEach((id,k)=>merged.set(id,(merged.get(id)??0)+p.w[k]));
    const row=[...merged],sum=p.w.reduce((a,b)=>a+b,0);
    for(const j of p.ids) {
      for(let k=0;k<4;k++) {
        ids[j+k]=row[k]?bones.indexOf(row[k][0]):0;weights[j+k]=(row[k]?.[1]??0)/sum;
      }
      count++;
    }
  }
  if(count) {
    attr.JOINTS_0=g.append(ids,4);attr.WEIGHTS_0=g.append(weights,4);
  }
  return count;
}

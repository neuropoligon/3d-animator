// Validate proposed arm tracks before they reach the wardrobe or shoulder fitter.
import {Rig, Skin, V, Q, accessor, pose, readClips} from './anim_fix_core.mjs';

//#GPT: veto a worse peak or total on either surface, and keep original motion on ties.
export function improves(before, after) {
  if (!before.length || before.length!==after.length) return false;
  let better=false;
  for (let j=0;j<before[0].length;j++) {
    let a=0,b=0,x=0,y=0;
    for (let i=0;i<before.length;i++) {
      const u=before[i][j], v=after[i][j];
      if (!Number.isFinite(u) || !Number.isFinite(v)) return false;
      a+=u; b+=v; x=Math.max(x,u); y=Math.max(y,v);
    }
    if (b>a || y>x) return false;
    better ||= b<a;
  }
  return better;
}

//#GPT: map the same primitives as Skin, keeping individual garment surfaces independent.
function surface(g,rig,lower) {
  const local=new Rig(g.json), skin=new Skin(g,local);
  const map=local.names.map(name=>rig.names.findIndex((v,i)=>name===v && rig.joints.has(i)));
  const faces=[], refs=[];
  let pi=0;
  for (const node of g.json.nodes) {
    if (node.mesh===undefined || node.skin===undefined) continue;
    for (const pr of g.json.meshes[node.mesh].primitives) {
      const a=pr.attributes;
      if (a.POSITION===undefined || a.JOINTS_0===undefined || a.WEIGHTS_0===undefined) continue;
      const part=skin.parts[pi++];
      if ((pr.mode??4)!==4) continue;
      const n=part.pos.length/3, remap=new Map();
      const idx=pr.indices===undefined?Array.from({length:n},(_,i)=>i):accessor(g,pr.indices);
      const weights=new Float32Array(n);
      for (let i=0;i<part.wt.length;i++) {
        const w=part.wt[i];
        if (w<=0) continue;
        const id=map[part.joints[part.jn[i]]];
        if (!(id>=0)) throw Error('Unmatched clearance bone');
        if (lower===undefined || id===lower || rig.isAncestor(lower,id)) weights[i>>2]+=w;
      }
      for (let i=0;i<idx.length;i+=3) {
        const u=idx[i],v=idx[i+1],w=idx[i+2];
        if (weights[u]+weights[v]+weights[w]<=1.5) continue;
        faces.push([u,v,w].map(j=>{
          if (!remap.has(j)) {remap.set(j,refs.length);refs.push([pi-1,j]);}
          return remap.get(j);
        }));
      }
    }
  }
  skin.sets.validate=refs;
  return {faces, points(W) {
    return skin.points({pos:map.map(i=>W.pos[i]),rot:map.map(i=>W.rot[i]),scl:map.map(i=>W.scl[i])},'validate');
  }};
}

//#GPT: intersect a segment with the triangle interior, skipping parallel and coplanar faces.
function crosses(p,q,a,b,c) {
  const d=V.sub(q,p), u=V.sub(b,a), v=V.sub(c,a), h=V.cross(d,v), det=V.dot(u,h);
  if (Math.abs(det)<1e-16) return false;
  const s=V.sub(p,a), x=V.dot(s,h)/det;
  if (x<0 || x>1) return false;
  const k=V.cross(s,u), y=V.dot(d,k)/det;
  if (y<0 || x+y>1) return false;
  const t=V.dot(v,k)/det;
  return t>0 && t<1;
}

//#GPT: reuse the hierarchy and refit its bounds on each sampled pose.
function tree(faces,points) {
  const node={};
  if (faces.length<=6) {node.faces=faces;return node;}
  const lo=[Infinity,Infinity,Infinity], hi=lo.map(v=>-v);
  for (const f of faces) for (let k=0;k<3;k++) {
    const x=points[f[0]][k];
    lo[k]=Math.min(lo[k],x);hi[k]=Math.max(hi[k],x);
  }
  const span=hi.map((x,i)=>x-lo[i]), k=span.indexOf(Math.max(...span));
  faces.sort((a,b)=>points[a[0]][k]-points[b[0]][k]);
  const m=faces.length>>1;
  node.l=tree(faces.slice(0,m),points);node.r=tree(faces.slice(m),points);
  return node;
}

//#GPT: update posed box extents bottom up.
function refit(n,p) {
  if (n.faces) {
    n.x=n.y=n.z=Infinity;n.X=n.Y=n.Z=-Infinity;
    for (const f of n.faces) for (const j of f) {
      const v=p[j];
      n.x=Math.min(n.x,v[0]); n.y=Math.min(n.y,v[1]); n.z=Math.min(n.z,v[2]);
      n.X=Math.max(n.X,v[0]); n.Y=Math.max(n.Y,v[1]); n.Z=Math.max(n.Z,v[2]);
    }
  } else {
    const a=n.l,b=n.r;
    refit(a,p);refit(b,p);
    n.x=Math.min(a.x,b.x);n.y=Math.min(a.y,b.y);n.z=Math.min(a.z,b.z);
    n.X=Math.max(a.X,b.X);n.Y=Math.max(a.Y,b.Y);n.Z=Math.max(a.Z,b.Z);
  }
}

//#GPT: count a forearm or bracer face at most once per sample.
function contacts(root,p,mesh,W) {
  const pts=mesh.points(W);
  let count=0;
  for (const f of mesh.faces) {
    const a=pts[f[0]],b=pts[f[1]],c=pts[f[2]];
    const x=Math.min(a[0],b[0],c[0]),y=Math.min(a[1],b[1],c[1]),z=Math.min(a[2],b[2],c[2]);
    const X=Math.max(a[0],b[0],c[0]),Y=Math.max(a[1],b[1],c[1]),Z=Math.max(a[2],b[2],c[2]);
    function hit(n) {
      if (x>n.X || y>n.Y || z>n.Z || X<n.x || Y<n.y || Z<n.z) return false;
      if (!n.faces) return hit(n.l)||hit(n.r);
      for (const face of n.faces) {
        const u=p[face[0]],v=p[face[1]],w=p[face[2]];
        if (crosses(a,b,u,v,w)||crosses(b,c,u,v,w)||crosses(c,a,u,v,w)||
            crosses(u,v,a,b,c)||crosses(v,w,a,b,c)||crosses(w,u,a,b,c)) return true;
      }
      return false;
    }
    if (hit(root)) count++;
  }
  return count;
}

//#GPT: compare the original motion and each proposed chain independently against the fitted cuirass.
export function selectTracks(model,piece,bracers,result) {
  if (!Object.keys(result.clips).length) return result;
  const rig=new Rig(model.json), chest=surface(piece,rig), clips=readClips(model);
  if (!chest.faces.length) throw Error('Missing clearance surface');
  const root=tree(chest.faces,chest.points(rig.rest));
  result.selection={};
  for (const side of ['L','R']) {
    const chain=rig.limbs['hand_'+side];
    const joints=[chain.upper,chain.lower,chain.end];
    const body=surface(model,rig,chain.lower);
    const targets=[body,...bracers.map(g=>surface(g,rig,chain.lower)).filter(x=>x.faces.length)];
    for (const clip of clips) {
      const label=clip.name, proposal=result.clips[label];
      if (!proposal || !result.stats[label][side]) continue;
      const tracks=proposal.tracks, before=[],after=[];
      const duration=clip.t1-clip.t0;
      const n=Math.max(12,Math.min(48,Math.ceil(duration*15)+1));
      for (let i=0;i<n;i++) {
        const f=duration*clip.fps*i/(n-1), key=Math.min(f,clip.frames-1);
        const a=Math.floor(key), b=Math.ceil(key);
        const P=pose(rig,clip,f);
        // Interpolate corrected local keys just as AnimationPlayer does.
        const first=pose(rig,clip,a), last=pose(rig,clip,b);
        for (const sample of [before,after]) {
          if (sample===after) for (const j of joints) {
            const keys=tracks[rig.names[j]];
            const lo=Q.norm(Q.mul(keys[a],first.r[j])),hi=Q.norm(Q.mul(keys[b],last.r[j]));
            P.r[j]=Q.slerp(lo,hi,key-a);
          }
          const W=rig.world(P), points=chest.points(W);
          refit(root,points);
          sample.push(targets.map(mesh=>contacts(root,points,mesh,W)));
        }
      }
      const keep=body.faces.length>0 && improves(before,after);
      (result.selection[label]??={})[side]={keep,before,after};
      if (!keep) {
        for (const j of joints) delete tracks[rig.names[j]];
        delete result.stats[label][side];
        if (!Object.keys(tracks).length) {delete result.clips[label];delete result.stats[label];}
      }
    }
  }
  return result;
}

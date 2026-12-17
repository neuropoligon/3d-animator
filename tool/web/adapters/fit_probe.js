//#GPT: Sample the actual preview after rebuilding. Opposing joints only, never the attachment bone.
globalThis.SF3DFitProbe = async (T,map,state,cancelled=()=>false) => {
  const {kind,roots,layers}=state,B=map.bones,V=T.Vector3;
  const checks={
    bracer:'arm hand',rerebrace:'forearm',glove:'forearm',greave:'thigh foot',cuisse:'shin',
    footwear:'shin',pauldron:'head neck',cuirass:'arm forearm thigh head',helmet:'spine1 arm',
    belt:'thigh forearm',hauberk:'forearm shin',tassets:'shin',fauld:'thigh',culet:'thigh',
    trousers:'forearm',gorget:'head arm',coif:'arm',hood:'arm',tunic:'forearm shin',vest:'arm',
    elbow:'spine1',poleyn:'forearm',skirt:'shin',codpiece:'thigh',undercloth:'forearm'
  };
  if(!checks[kind])return null;
  const end={arm:'forearm',forearm:'hand',shin:'foot',foot:'toe',thigh:'shin',neck:'head',spine1:'neck'};
  const anchor={bracer:'forearm',cuisse:'thigh',greave:'shin',rerebrace:'arm',helmet:'head',footwear:'foot',
    glove:'hand',cuirass:'spine1',pauldron:'arm',tassets:'thigh',gorget:'neck',hood:'head',coif:'head'};
  const norm=s=>s.replace(/[^a-z0-9]/gi,'').toLowerCase();
  const names=new Map(Object.entries(B).map(([k,b])=>[norm(b.name),k]));
  const keys=Object.keys(B).filter(k=>checks[kind].split(' ').includes(k.split('_')[0]));
  const rest=Object.fromEntries(Object.entries(B).map(([k,b])=>[k,new V(...b.pos)]));
  function collect(groups,k,budget){
    const meshes=[],points=[],parts=[];
    for(const g of groups) {
      g.updateWorldMatrix(true,true);
      g.traverse(o=>{if(o.isMesh&&o.geometry.attributes.position)meshes.push(o)});
    }
    const count=meshes.reduce((n,m)=>n+m.geometry.attributes.position.count,0);
    for(const m of meshes){
      const skin=state.skins?.get(m);
      const {position:p,skinIndex:ids=skin?.index,skinWeight:w=skin?.weight}=m.geometry.attributes;
      const joints=skin?skin.bones.map(b=>names.get(norm(b))):m.skeleton?.bones.map(b=>names.get(norm(b.name)));
      if(budget===Infinity)parts.push({offset:points.length,count:p.count,index:m.geometry.index});
      for(let i=0;i<p.count;i+=Math.max(1,Math.ceil(count/budget))){
        const v=new V().fromBufferAttribute(p,i).applyMatrix4(m.isSkinnedMesh?m.bindMatrix:m.matrixWorld);
        const weights=[];
        if(ids&&w&&joints)for(let j=0;j<4;j++){
          const key=joints[ids.array[4*i+j]],weight=w.array[4*i+j];
          if(key&&weight>0)weights.push([key,weight]);
        }
        if(!weights.length){
          const base=anchor[k]||'hips';
          const side=rest.arm_L&&v.distanceToSquared(rest.arm_L)<v.distanceToSquared(rest.arm_R||rest.arm_L)?'_L':'_R';
          weights.push([B[base]?base:B[base+side]?base+side:'hips',1]);
        }
        points.push({v,weights});
      }
    }
    return budget===Infinity?{points,parts}:points;
  }
  const points=collect(roots,kind,1400);
  if(!points.length)return null;
  const close=layers.map(l=>({...l,points:collect(l.roots,l.kind,700)})).filter(l=>l.points.length);
  //#GPT: Use the same sampled vertices as the asynchronous motion probe.
  if(state.measure)state.measure(SF3DFitRules.seam(T,map,state,close));
  const cell=Math.max(.00001,(B.spine1?.radius||B.hips.radius)*.085);
  const nearby=new Map();
  let best=null;
  let start=performance.now();
  for(const sample of map.samples){
    if(performance.now()-start>8){
      await new Promise(resolve=>setTimeout(resolve,0));
      if(cancelled())return null;
      start=performance.now();
    }
    const pose={},rotation={};
    for(const [key,t] of Object.entries(sample.transforms)){
      pose[key]=new V().fromArray(t);rotation[key]=new T.Quaternion().fromArray(t,3);
    }
    const scratch=new V();
    function move({v,weights}){
      const q=new V();let total=0;
      for(const [key,w] of weights)if(pose[key]){
        q.addScaledVector(scratch.copy(v).sub(rest[key]).applyQuaternion(rotation[key]).add(pose[key]),w);total+=w;
      }
      return total?q.divideScalar(total):v;
    }
    const moved=points.map(move);
    function record(label,hits,ghost,layer){
      if(hits.length<Math.max(3,points.length*.003))return;
      const score=hits.reduce((s,h)=>s+h.level,0);
      if(layer)nearby.set(label,Math.max(score,nearby.get(label)||0));
      if(!best||best.score<score)best={score,label,hits,sample,ghost,moved,layer,cell,rest:points,
        surface:()=>{
          const full=collect(roots,kind,Infinity);
          return full.parts.map(({offset,count,index})=>{
            const g=new T.BufferGeometry().setFromPoints(full.points.slice(offset,offset+count).map(move));
            if(index)g.setIndex(index.clone());
            g.computeVertexNormals();
            return g;
          });
        }};
    }
    for(const key of keys){
      const a=pose[key],base=key.split('_')[0],z=pose[end[base]+key.slice(base.length)]||a;
      if(!a)continue;
      const r=B[key].radius*(base==='hand'?.45:.83);
      const axis=z.clone().sub(a),len=axis.lengthSq(),hits=[];
      for(let i=0;i<moved.length;i++){
        const d=scratch.copy(moved[i]).sub(a);
        const f=len?d.dot(axis)/len:.5;
        if(f<.13||f>1.1)continue;
        const dist=d.addScaledVector(axis,-Math.min(1,f)).length();
        if(dist<r+cell)hits.push({i,level:dist<r?2:1});
      }
      record(key,hits,{a,z,r},false);
    }
    // Neighbour proximity is amber only. Sparse samples cannot prove a triangle crossing.
    const hash=(x,y,z)=>x*16777216+y*4096+z;
    const bounds=new T.Box3().setFromPoints(moved).expandByScalar(cell);
    for(const l of close){
      const grid=new Map(),other=l.points.map(move),hits=[];
      for(const v of other){
        if(!bounds.containsPoint(v))continue;
        const id=hash(Math.floor(v.x/cell),Math.floor(v.y/cell),Math.floor(v.z/cell));
        if(!grid.has(id))grid.set(id,[]);
        grid.get(id).push(v);
      }
      if(!grid.size)continue;
      outer:for(let i=0;i<moved.length;i++){
        const v=moved[i],id=hash(Math.floor(v.x/cell),Math.floor(v.y/cell),Math.floor(v.z/cell));
        for(let x=-1;x<=1;x++)for(let y=-1;y<=1;y++)for(let z=-1;z<=1;z++){
          const group=grid.get(id+hash(x,y,z));
          if(group?.some(q=>q.distanceToSquared(v)<cell*cell)){
            hits.push({i,level:1});continue outer;
          }
        }
      }
      record(l.id,hits,other,true);
    }
  }
  if(best)best.nearby=[...nearby].sort((a,b)=>b[1]-a[1]).map(([id])=>id).filter(id=>id!==best.label);
  return best;
};

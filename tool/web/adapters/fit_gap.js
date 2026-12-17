//#GPT: Correct the inner radius relative to the actual supporting layer.
// Distances use model units. Missing samples and hand-shaped cells stay fixed.
globalThis.SF3DGap = {
  //#GPT: Trace the inner wall in the same 16 x 24 cells used by Blender.
  trees:new WeakMap(),
  meshes(T,parts,matrix){
    // Keep BVHs in part space. Moving a slider changes the placement, not the topology.
    return parts.map(({geo})=>{
      const pos=geo.attributes.position;
      let saved=this.trees.get(geo);
      if(!saved||saved.pos!==pos||saved.version!==pos.version||saved.index!==geo.index){
        const copy=new T.BufferGeometry();
        copy.setAttribute('position',pos.clone());
        if(geo.index)copy.setIndex(geo.index.clone());
        copy.computeBoundsTree();
        const mesh=new T.Mesh(copy,new T.MeshBasicMaterial({side:T.DoubleSide}));
        saved={mesh,pos,index:geo.index,version:pos.version};
        this.trees.set(geo,saved);
      }
      saved.mesh.matrixWorld.copy(matrix);
      return saved.mesh;
    });
  },
  //#GPT: Share the BVH with the rigid alignment pass.
  ready(T,parts,matrix,L,skin,grid,need,ed,rs,off,t0,t1,onConflict){
    const n=grid.length,m=grid[0].length,meshes=this.meshes(T,parts,matrix);
    {
      const ray=new T.Raycaster();ray.firstHitOnly=true;ray.far=L.len;
      const times=grid.map((_,i)=>t0+(i+.5)*(t1-t0)/n);
      const wall=grid.map((row,i)=>{
        const o=L.A.clone().addScaledVector(L.u,times[i]*L.len);
        return row.map((factor,j)=>{
          const hits=rs[i][j];
          if(!hits.length||!skin[i][j])return null;
          const a=-Math.PI+(j+.5)*2*Math.PI/m;
          ray.set(o,L.p1.clone().multiplyScalar(Math.cos(a)).addScaledVector(L.p2,Math.sin(a)));
          const hit=ray.intersectObjects(meshes,false)[0];
          return hit?Math.min(hit.distance,hits[Math.floor(hits.length/10)])*factor:null;
        });
      });
      const target=this.solve(wall,skin,off,{times,edited:ed,onConflict});
      grid.forEach((row,i)=>row.forEach((v,j)=>{
        if(wall[i][j])row[j]=Math.max(need[i][j],v*target[i][j]/wall[i][j]);
      }));
    }
  },
  //#GPT: Use the same incompatible-wall test before alignment and local balancing.
  conflict(wall,support,gap){
    // A broad mixture of penetrations and air pockets needs a new axis/shape.
    let known=0,deep=0,loose=0;
    wall.forEach((row,i)=>row.forEach((r,j)=>{
      const s=support[i][j];
      if(!(r>0&&s>0&&Number.isFinite(s+r)))return;
      known++;if(r<.92*s)deep++;if(r>1.08*s+gap)loose++;
    }));
    return known>0&&deep*4>=known&&loose*4>=known;
  },
  //#GPT: Preserve the warning when centering cannot resolve opposing constraints.
  solve(wall,support,gap,options={}){
    const {edited,ceiling,times}=options;
    const n=wall.length,m=wall[0].length;
    if(SF3DGap.conflict(wall,support,gap)){
      options.onConflict?.();
      return wall;
    }
    const raw=wall.map((row,i)=>row.map((r,j)=>{
      const s=support[i][j];
      if(!(s>0&&r>.75*s&&r<1.6*s)||!Number.isFinite(s+r))return 0;
      const diff=s+gap-r;
      const allowance=Math.max(.035*s,.35*gap);
      // Pull only part of the excess in. Cap contact relief separately.
      return diff>0?Math.min(diff,.04*s):Math.max(-.045*s,.55*Math.min(0,diff+allowance));
    }));
    return wall.map((row,i)=>row.map((r,j)=>{
      const s=support[i][j],d=raw[i][j];
      if(!d||edited?.[i]?.[j]>0||i===0||i===n-1)return r;
      const t=times?.[i]??(i+.5)/n;
      const taper=Math.max(0,Math.min(1,(Math.min(t,1-t)-.10)/.15));
      if(!taper)return r;
      let total=0;
      for(let di=-1;di<=1;di++)for(let dj=-1;dj<=1;dj++){
        const val=raw[i+di][(j+dj+m)%m];
        // An unknown or tight neighbour blocks inward motion.
        if(d<0&&val>=0)return r;
        total+=val*(di?1:2)*(dj?1:2);
      }
      const smooth=total/16;
      const change=d<0?Math.max(d,Math.min(0,smooth)):Math.min(d,Math.max(d*.5,smooth));
      const cap=ceiling?.[i]?.[j]??Infinity;
      return r+Math.min(Math.max(0,cap-r),change*taper);
    }));
  }
};

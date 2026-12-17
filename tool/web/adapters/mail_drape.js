//#GPT: Relax a mail grid along both directions. Share weights across the thickness and UV seam.
globalThis.SF3DMail=(()=>{
  function blend(samples){
    const map=new Map();
    for(const [[bones,weights],factor] of samples)for(let k=0;k<4;k++){
      if(weights[k]>0)map.set(bones[k],(map.get(bones[k])||0)+weights[k]*factor);
    }
    const best=[...map].sort((a,b)=>b[1]-a[1]).slice(0,4);
    const sum=best.reduce((s,x)=>s+x[1],0);
    if(!sum)return samples[0][0];
    while(best.length<4)best.push([best[0][0],0]);
    return [best.map(x=>x[0]),best.map(x=>x[1]/sum)];
  }
  //#GPT: Use only adjacent cloth samples, never the opposite lip of a cut.
  function relax(rows,wrap,clearance,limit){
    const width=rows[0].length;
    const nodes=rows.flat();
    rows.forEach((row,i)=>row.forEach((q,j)=>{
      q.near=[row[wrap?(j+width-1)%width:j-1],row[wrap?(j+1)%width:j+1],
        q.edge?null:rows[i-1]?.[j],q.edge?null:rows[i+1]?.[j]].filter(x=>x&&x.free>0);
      q.origin=q.p.clone();
    }));
    const active=nodes.filter(q=>q.free>0&&q.near.length>=2);
    for(let n=0;n<6;n++){
      for(const q of active){
        const avg=q.p.clone().set(0,0,0),samples=[[q.w,1]];
        for(const v of q.near){avg.add(v.p);samples.push([v.w,q.free/q.near.length])}
        const step=avg.multiplyScalar(1/q.near.length).sub(q.p);
        // Keep the hem length. Only smooth around the circumference at an open edge.
        const delta=q.p.clone().addScaledVector(step,.56*q.free).sub(q.origin).clampLength(0,limit);
        q.next=q.origin.clone().add(delta);q.weights=blend(samples);
      }
      for(const q of active){q.p.copy(q.next);q.w=q.weights}
    }
    for(const q of active){
      const c=clearance(q.p);
      if(!c||!Number.isFinite(c.d)||c.d<q.gap-2*limit){q.p.copy(q.origin);continue}
      if(c.d<q.gap)q.p.addScaledVector(c.n,q.gap-c.d);
      if(q.p.distanceTo(q.origin)>limit*1.5||q.blocked?.(q.p))q.p.copy(q.origin);
    }
    return rows;
  }
  //#GPT: Normalize by each ring's arc length. The two rear edges differ by whole tiles.
  function alignUV(uv,points,neck,height){
    const last=uv.length-1, widths=uv[0].map((p,i)=>uv[last][i][0]-p[0]);
    const low=widths.filter((w,i)=>w>0&&points[0][i].y<=neck+.01*height).sort((a,b)=>a-b);
    if(!low.length)return;
    const tiles=Math.max(1,Math.round(low[low.length>>2]));
    for(let i=0;i<widths.length;i++){
      const left=uv[0][i][0],w=widths[i];
      if(!(w>0))continue;
      for(const col of uv){
        const src=col[i][0],fixed=((src-left)/w-.5)*tiles;
        col[i][0]=fixed;
      }
    }
  }
  return {relax,blend,alignUV};
})();
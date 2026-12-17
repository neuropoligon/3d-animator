//#GPT: Estimate the transverse centre and tilt from opposing wall clearances.
// Rows use axial fractions; column 0 points along the limb's first radial basis.
globalThis.SF3DAxis=(()=>{
  const TAU=2*Math.PI;
  const median=a=>a.sort((x,y)=>x-y)[a.length>>1];
  function estimate(wall,skin,times,length){
    const rows=[],radii=[],m=wall[0].length;
    if(m%2||!(length>0))return null;
    for(let i=0;i<times.length;i++){
      const t=times[i];
      if(t<.1||t>.9)continue;
      let xx=0,xy=0,yy=0,bx=0,by=0,count=0;
      for(let j=0;j<m/2;j++){
        const k=j+m/2,a=skin[i][j],b=skin[i][k],u=wall[i][j],v=wall[i][k];
        if(!(a>0&&b>0&&u>.55*a&&u<1.7*a&&v>.55*b&&v<1.7*b))continue;
        const x=Math.cos(TAU*j/m),y=Math.sin(TAU*j/m);
        const e=((a-u)-(b-v))*.5;
        xx+=x*x;xy+=x*y;yy+=y*y;bx+=e*x;by+=e*y;
        radii.push(a,b);count++;
      }
      const det=xx*yy-xy*xy;
      if(count>=m/5&&det>.09*count*count)
        rows.push({t,x:(yy*bx-xy*by)/det,y:(xx*by-xy*bx)/det});
    }
    if(rows.length<4||rows.at(-1).t-rows[0].t<.22)return null;
    const r=median(radii),mid=(rows[0].t+rows.at(-1).t)/2;
    // Median of slopes across separated sections rejects isolated cuffs and fittings.
    const slope=key=>{
      const all=[];
      for(const a of rows)for(const b of rows)if(b.t-a.t>.16)all.push((b[key]-a[key])/(b.t-a.t));
      return median(all);
    };
    let dx=slope('x'),dy=slope('y');
    const k=Math.min(1,length*Math.tan(4*Math.PI/180)/(Math.hypot(dx,dy)||1e-12));
    dx*=k;dy*=k;
    let x=median(rows.map(a=>a.x-(a.t-mid)*dx)),y=median(rows.map(a=>a.y-(a.t-mid)*dy));
    const max=Math.max(...[0,1].map(t=>Math.hypot(x+(t-mid)*dx,y+(t-mid)*dy)));
    if(max<.012*r)return null;
    const scale=Math.min(.85,.13*r/max);
    return {mid,x:x*scale,y:y*scale,dx:dx*scale,dy:dy*scale,r};
  }

  //#GPT: Compare on identical rays. Do not trade a smaller average for deeper contact.
  function accept(before,after,skin,r,gap,rigid=false){
    let lost=0,n=0,old=0,cost=0,worst=0,was=0,loss=0,newLoss=0;
    for(let i=0;i<before.length;i++)for(let j=0;j<before[i].length;j++){
      const s=skin[i][j],a=before[i][j],b=after[i][j];
      if(!(s>0))continue;
      if(!(a>0)){
        if(rigid&&b>0&&b<s)return false;
        continue;
      }
      // A rotating rim may leave a sampling plane. Never discard an existing contact.
      if(rigid&&b===0&&a>=s&&(!before[i-1]?.[j]||!before[i+1]?.[j])){lost++;continue}
      if(!(b>0&&Number.isFinite(b)))return false;
      const u=a-s,v=b-s;
      if(v<Math.min(u,rigid?0:gap)-1e-6*r&&(!rigid||u>=0))return false;
      old+=(u-gap)**2;cost+=(v-gap)**2;
      was=Math.min(was,u);worst=Math.min(worst,v);
      loss+=Math.min(0,u)**2;newLoss+=Math.min(0,v)**2;
      n++;
    }
    return lost<=.04*n&&n>=24&&cost<old*.985&&worst>=was-.003*r&&newLoss<=loss+1e-10*r*r;
  }
  function choose(wall,skin,times,length,gap,trial,rigid=false){
    // The local fitter already flags conflicting sections. Never mask those by moving the axis.
    if(globalThis.SF3DGap?.conflict(wall,skin,gap))return null;
    const f=estimate(wall,skin,times,length);
    if(!f)return null;
    for(const scale of [1,.5]){
      const q={...f,x:f.x*scale,y:f.y*scale,dx:f.dx*scale,dy:f.dy*scale};
      const next=trial(q);
      if(next&&accept(wall,next,skin,q.r,gap,rigid))return {q,next};
    }
    return null;
  }

  //#GPT: Translate the ring centres along one line, then project onto the original rays.
  function profile(wall,skin,times,length,gap,ceiling,protectLayer=false){
    const m=wall[0].length;
    let deep=0,known=0;
    wall.forEach((row,i)=>row.forEach((r,j)=>{
      const s=skin[i][j];
      if(r>0&&s>0){known++;if(r<.92*s)deep++}
    }));
    const proposal=choose(wall,skin,times,length,gap,q=>wall.map((row,i)=>{
      const x=q.x+q.dx*(times[i]-q.mid),y=q.y+q.dy*(times[i]-q.mid);
      return row.map((r,j)=>{
        if(!(r>0&&skin[i][j]>0))return r;
        const a=TAU*j/m,along=x*Math.cos(a)+y*Math.sin(a),across=y*Math.cos(a)-x*Math.sin(a);
        const index=j-Math.asin(Math.max(-1,Math.min(1,across/r)))*m/TAU;
        const base=Math.floor(index),u=(base+m)%m;
        if(!(row[u]>0&&row[(u+1)%m]>0))return r;
        const radius=row[u]+(row[(u+1)%m]-row[u])*(index-base);
        const target=along+Math.sqrt(Math.max(0,radius*radius-across*across));
        // Keep a movement reserve on the tight side and feather into the original rims.
        const s=skin[i][j],reserve=Math.max(gap,.08*s);
        const floor=protectLayer||deep>.1*known?r:Math.min(r,s+reserve);
        const limit=Math.min(s+gap+.02*s,ceiling?.[i]?.[j]??Infinity);
        const safe=Math.max(floor,Math.min(target,Math.max(r,limit)));
        const edge=Math.min(i,wall.length-1-i)/Math.max(1,.15*(wall.length-1));
        return r+(safe-r)*Math.min(1,edge);
      });
    }));
    return proposal?.next||wall;
  }
  //#GPT: Recast real mesh walls after each rigid trial, retaining the original scale and reflection.
  function ready(T,parts,M,L,supportAt,gap){
    const times=Array.from({length:16},(_,i)=>(i+.5)/16);
    const dirs=Array.from({length:24},(_,j)=>L.p1.clone().multiplyScalar(Math.cos(TAU*j/24))
      .addScaledVector(L.p2,Math.sin(TAU*j/24)));
    const origins=times.map(t=>L.A.clone().addScaledVector(L.u,t*L.len));
    const ray=new T.Raycaster();ray.firstHitOnly=true;ray.far=L.len;
    const sample=matrix=>{
      const meshes=SF3DGap.meshes(T,parts,matrix);
      return origins.map(o=>dirs.map(d=>{
        ray.set(o,d);
        return ray.intersectObjects(meshes,false)[0]?.distance||0;
      }));
    };
    const placed=q=>{
      const pivot=L.A.clone().addScaledVector(L.u,L.len*q.mid);
      const dest=pivot.clone().addScaledVector(L.p1,q.x).addScaledVector(L.p2,q.y);
      const axis=L.u.clone().multiplyScalar(L.len).addScaledVector(L.p1,q.dx).addScaledVector(L.p2,q.dy).normalize();
      return new T.Matrix4().makeTranslation(dest.x,dest.y,dest.z)
        .multiply(new T.Matrix4().makeRotationFromQuaternion(new T.Quaternion().setFromUnitVectors(L.u,axis)))
        .multiply(new T.Matrix4().makeTranslation(-pivot.x,-pivot.y,-pivot.z)).multiply(M);
    };
    const wall=sample(M);
    const skin=origins.map((o,i)=>dirs.map((d,j)=>supportAt(times[i],TAU*j/24,o,d)));
    const result=choose(wall,skin,times,L.len,gap,q=>sample(placed(q)),true);
    return result?placed(result.q):M;
  }
  return {estimate,accept,choose,profile,ready};
})();

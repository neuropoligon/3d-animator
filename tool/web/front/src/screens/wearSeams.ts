const smooth=(t:number)=>{
  t=Math.min(1,Math.max(0,t));
  return t*t*(3-2*t);
};

//#GPT: the source buttock weights extend above the waistband. Transfer only
// the upper part of the thigh influence. Both palettes use the same goblin
// rest coordinates, so the quadriceps must stay free at both ends of evolution.
export function anchorWaist(pilot:Float32Array,bones:Uint8Array|Uint16Array|Uint32Array,
  weights:Float32Array,palette:string[]) {
  const index=(key:string)=>palette.findIndex(name=>name.split(/[:_]/).pop()===key);
  const hips=index('Hips'),left=index('LeftUpLeg'),right=index('RightUpLeg');
  if(Math.min(hips,left,right)<0) throw Error('Missing pelvis joints');
  for(let i=0,k=0;i<pilot.length;i+=3,k+=4) {
    const y=pilot[i+1];
    if(y<.395 || y>.68) continue;
    const back=smooth((-.015-pilot[i+2])/.056);
    const leg=smooth((pilot[i+2]+.067)/.062)*smooth((Math.abs(pilot[i])-.023)/.044);
    const amount=smooth((y-.395-.017*back)/(.128+.005*back))*(1-leg*(1-smooth((y-.507)/.04)));
    let slot=-1,transfer=0,weakest=k;
    for(let b=k;b<k+4;b++) {
      if(bones[b]===hips) slot=b;
      if(bones[b]===left || bones[b]===right) {
        const part=weights[b]*amount;
        transfer+=part;
        weights[b]-=part;
      }
      if(weights[b]<weights[weakest]) weakest=b;
    }
    if(transfer===0) continue;
    if(slot<0) {
      slot=weakest;
      bones[slot]=hips;
    }
    weights[slot]+=transfer;
  }
}

//#GPT: find the two open hems around the sleeve roots after welding UV splits.
// The inner and outer fabric have distinct rings. Join only matching outer rims.
export function shirtSeam(p:Float32Array,tri:Uint16Array|Uint32Array,uv:Float32Array) {
  const ids=new Map<string,number>(),weld=new Uint32Array(p.length/3);
  for(let i=0;i<weld.length;i++) {
    const key=[0,1,2].map(d=>Math.round(p[3*i+d]*1e5)).join(',');
    if(!ids.has(key)) ids.set(key,i);
    weld[i]=ids.get(key)!;
  }
  const boundary=new Map<number,[number,number]>();
  for(let i=0;i<tri.length;i+=3) for(let d=0;d<3;d++) {
    const a=weld[tri[i+d]],b=weld[tri[i+(d+1)%3]];
    if(a===b) continue;
    const key=Math.min(a,b)*weld.length+Math.max(a,b);
    if(!boundary.delete(key)) boundary.set(key,[a,b]);
  }
  const links=new Map<number,number>();
  for(const [a,b] of boundary.values()) links.set(a,b);
  const loops:{ring:number[];radius:number;low:number;high:number}[]=[];
  while(links.size) {
    const start=links.keys().next().value!;
    let i=start,radius=0,low=1,high=0;
    const ring:number[]=[];
    while(links.has(i)) {
      ring.push(i);
      radius+=Math.hypot(p[i*3],p[i*3+2]+.023);
      low=Math.min(low,p[i*3+1]);high=Math.max(high,p[i*3+1]);
      const next=links.get(i)!;
      links.delete(i); i=next;
    }
    if(i===start && ring.length>=32 && low>.70 && high<.86)
      loops.push({ring,radius:radius/ring.length,low,high});
  }
  loops.sort((a,b)=>b.radius-a.radius);
  const lower=loops.find(l=>l.low<.75 && l.high<.80)?.ring;
  const upper=loops.find(l=>l.low>.75 && l.high>.81)?.ring;
  if(!lower || !upper || lower.length!==upper.length) return;
  // Align the centre front on both rings, then walk round in the same direction.
  const align=(ring:number[])=>{
    const first=ring.reduce((a,b)=>p[3*a+2]>p[3*b+2]?a:b);
    const pos=ring.indexOf(first);
    const step=p[3*ring[(pos+1)%ring.length]]>p[3*first]?1:-1;
    return ring.map((_,k)=>ring[(pos+k*step+ring.length)%ring.length]);
  };
  // Separate UV island for the gusset: interpolating across the two original
  // islands samples the black margin of the atlas. Use the plain cloth panel.
  const n=lower.length,base=weld.length,count=base+2*(n+1);
  const points=new Float32Array(count*3),tex=new Float32Array(count*2);
  points.set(p);tex.set(uv);
  const indices=count>65535?new Uint32Array(tri.length+n*6):new Uint16Array(tri.length+n*6);
  indices.set(tri);
  const bottom=align(lower),top=align(upper);
  for(let i=0;i<=n;i++) {
    const a=base+i*2,b=bottom[i%n]*3,c=top[i%n]*3;
    points.set(p.subarray(b,b+3),a*3);
    points.set(p.subarray(c,c+3),a*3+3);
    const u=.065+.05*i/n;
    tex.set([u,.852,u,.891],a*2);
    if(i<n) indices.set([a,a+2,a+1,a+1,a+2,a+3],tri.length+i*6);
  }
  return {points,indices,tex};
}

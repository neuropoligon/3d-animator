// Shape checks run on a private copy of each render mesh in its rest pose.
export type ScanPart={name:string;points:Float32Array;indices?:Uint32Array}
export type MeshStats={name:string;faces:number;boundary:number;multiple:number;duplicate:number;
  degenerate:number;winding:number;crossings:number|null;examples:number[][]}

//#GPT: count transverse intersections. Shared vertices, tangencies and coplanar
// neighbours are excluded. The candidate limit keeps dense scans responsive.
function crossings(p:Float32Array,f:number[],weld:Uint32Array,axis:number,eps:number,examples:number[][]) {
  const size=f.length/3
  if(size>150000)return null
  const boxes=new Float32Array(size*6)
  const order=new Uint32Array(size)
  for(let i=0;i<size;i++){
    order[i]=i
    for(let k=0;k<3;k++){
      const a=p[3*f[i*3]+k],b=p[3*f[i*3+1]+k],c=p[3*f[i*3+2]+k]
      boxes[i*6+k]=Math.min(a,b,c)
      boxes[i*6+k+3]=Math.max(a,b,c)
    }
  }
  order.sort((a,b)=>boxes[6*a+axis]-boxes[6*b+axis])
  function cuts(i:number,j:number){
    const a=3*f[j],b=3*f[j+1],c=3*f[j+2]
    const ux=p[b]-p[a],uy=p[b+1]-p[a+1],uz=p[b+2]-p[a+2]
    const vx=p[c]-p[a],vy=p[c+1]-p[a+1],vz=p[c+2]-p[a+2]
    const x=uy*vz-uz*vy,y=uz*vx-ux*vz,z=ux*vy-uy*vx
    const norm=x*x+y*y+z*z,tol=eps*Math.sqrt(norm)
    for(let k=0;k<3;k++){
      const r=3*f[i+k],s=3*f[i+(k+1)%3]
      const rx=p[r]-p[a],ry=p[r+1]-p[a+1],rz=p[r+2]-p[a+2]
      const sx=p[s]-p[a],sy=p[s+1]-p[a+1],sz=p[s+2]-p[a+2]
      const dr=x*rx+y*ry+z*rz,ds=x*sx+y*sy+z*sz
      if(!((dr>tol&&ds< -tol)||(dr< -tol&&ds>tol)))continue
      const t=dr/(dr-ds),dx=rx+t*(sx-rx),dy=ry+t*(sy-ry),dz=rz+t*(sz-rz)
      const u=(x*(dy*vz-dz*vy)+y*(dz*vx-dx*vz)+z*(dx*vy-dy*vx))/norm
      const v=(x*(uy*dz-uz*dy)+y*(uz*dx-ux*dz)+z*(ux*dy-uy*dx))/norm
      if(u>1e-6&&v>1e-6&&u+v<1-1e-6)return true
    }
    return false
  }
  let count=0,budget=12000000
  for(let i=0;i<size;i++){
    const a=order[i]*6,ia=order[i]*3
    next:for(let j=i+1;j<size;j++){
      const b=order[j]*6,ib=order[j]*3
      if(boxes[b+axis]>boxes[a+axis+3])break
      if(--budget<0)return null
      for(let k=0;k<3;k++)if(boxes[b+k]>boxes[a+3+k]||boxes[a+k]>boxes[b+3+k])continue next
      for(let k=0;k<3;k++)for(let l=0;l<3;l++)if(weld[f[ia+k]]===weld[f[ib+l]])continue next
      if(cuts(ia,ib)||cuts(ib,ia)){
        count++
        if(examples.length<12)examples.push([...f.slice(ia,ia+3),...f.slice(ib,ib+3)])
      }
    }
  }
  return count
}

//#GPT: merge coincident positions for counting edges only, leaving UVs,
// weights and morph attributes in the viewer completely untouched.
export function scanMesh({name,points:p,indices}:ScanPart):MeshStats{
  const n=p.length/3,count=indices?.length??n
  if(!n||!Number.isInteger(n)||count%3||count>2400000||n>1500000)throw Error('mesh_size')
  const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity]
  for(let i=0;i<p.length;i++){
    const x=p[i],k=i%3
    if(!Number.isFinite(x))throw Error('position')
    min[k]=Math.min(min[k],x);max[k]=Math.max(max[k],x)
  }
  const span=max.map((v,k)=>v-min[k]),extent=Math.max(...span)
  const eps=(extent||1)*1e-6
  const weld=new Uint32Array(n),coords=new Map<string,number>()
  for(let i=0;i<n;i++){
    const k=3*i
    const key=Math.round((p[k]-min[0])/eps)+'/'+Math.round((p[k+1]-min[1])/eps)+'/'+Math.round((p[k+2]-min[2])/eps)
    let id=coords.get(key)
    if(id===undefined){id=i;coords.set(key,id)}
    weld[i]=id
  }
  const edges=new Map<number,number>(),seen=new Set<string>(),valid:number[]=[]
  const stats:MeshStats={name,faces:count/3,boundary:0,multiple:0,duplicate:0,degenerate:0,winding:0,crossings:null,examples:[]}
  function edge(a:number,b:number){
    const key=Math.min(a,b)*n+Math.max(a,b)
    const state=edges.get(key)??0
    // First sign stores orientation, second use flags a same-direction pair.
    edges.set(key,!state?(a<b?1:-1):Math.abs(state)===1?((state>0)===(a<b)?-2:2):3)
  }
  for(let k=0;k<count;k+=3){
    const i=indices?indices[k]:k,j=indices?indices[k+1]:k+1,l=indices?indices[k+2]:k+2
    if(Math.max(i,j,l)>=n)throw Error('index')
    const a=weld[i],b=weld[j],c=weld[l]
    const u=p[3*j]-p[3*i],v=p[3*j+1]-p[3*i+1],w=p[3*j+2]-p[3*i+2]
    const x=p[3*l]-p[3*i],y=p[3*l+1]-p[3*i+1],z=p[3*l+2]-p[3*i+2]
    if(a===b||b===c||a===c||Math.hypot(v*z-w*y,w*x-u*z,u*y-v*x)<=eps*eps){
      stats.degenerate++;continue
    }
    const low=Math.min(a,b,c),high=Math.max(a,b,c),key=low+'/'+(a+b+c-low-high)+'/'+high
    if(seen.has(key)){stats.duplicate++;continue}
    seen.add(key);edge(a,b);edge(b,c);edge(c,a);valid.push(i,j,l)
  }
  for(const state of edges.values()){
    if(Math.abs(state)===1)stats.boundary++
    if(state===3)stats.multiple++
    if(state===-2)stats.winding++
  }
  stats.crossings=crossings(p,valid,weld,span.indexOf(extent),eps,stats.examples)
  return stats
}

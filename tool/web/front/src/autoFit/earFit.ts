import {Vector3} from 'three';
import type {Anatomy} from './anatomy';
import type {faceMap} from './faceMap';
import type {Glb,Part} from './glb';
import {earShell} from './earShell';
import {addAttachment,type Attachment} from './fitAttachment';

type MapData=ReturnType<typeof faceMap>;
export type EarData=Attachment & {uv?:Float32Array;material?:number};

//#GPT: sample a continuous patch of the original ear's UV island.
// A planar chart avoids pulling the old pointed tip across the new helix.
function chart(input:Part,a:Anatomy,h:number,uv:Float32Array,side:number) {
  const size=512,grid=new Uint16Array(size*size),active=new Set<number>(),p=new Vector3();
  for(let i=0;i<input.points.length;i+=3){
    a.local(p.fromArray(input.points,i));
    const x=side*p.x/h,y=(1-p.y)/h,z=p.z/h;
    if(x>.34&&x<.64&&y>.28&&y<.69&&z>-.25&&z<.13)active.add(i/3);
  }
  const ids=input.indices;
  for(let k=0;k<ids.length;k+=3){
    const i=ids[k],j=ids[k+1],l=ids[k+2];
    if(!active.has(i)||!active.has(j)||!active.has(l))continue;
    const ax=uv[i*2]*size,ay=uv[i*2+1]*size,bx=uv[j*2]*size,by=uv[j*2+1]*size;
    const cx=uv[l*2]*size,cy=uv[l*2+1]*size;
    const det=(bx-ax)*(cy-ay)-(cx-ax)*(by-ay);
    if(!det||Math.max(ax,bx,cx)-Math.min(ax,bx,cx)>size/4||Math.max(ay,by,cy)-Math.min(ay,by,cy)>size/4)continue;
    for(let y=Math.max(0,Math.ceil(Math.min(ay,by,cy)));y<=Math.min(size-1,Math.max(ay,by,cy));y++)
      for(let x=Math.max(0,Math.ceil(Math.min(ax,bx,cx)));x<=Math.min(size-1,Math.max(ax,bx,cx));x++){
        const u=((x-ax)*(cy-ay)-(y-ay)*(cx-ax))/det,v=((bx-ax)*(y-ay)-(by-ay)*(x-ax))/det;
        if(u>=0&&v>=0&&u+v<=1)grid[y*size+x]=1;
      }
  }
  let best=0;
  for(let i=size+1;i<grid.length;i++)if(grid[i]&&i%size){
    grid[i]+=Math.min(grid[i-1],grid[i-size],grid[i-size-1]);
    if(grid[i]>grid[best])best=i;
  }
  const width=grid[best];
  if(width<4)return;
  return {x:(best%size-(width-1)/2)/size,y:(Math.floor(best/size)-(width-1)/2)/size,r:(width-2)*.49/size};
}

//#GPT: only substitute a rounded target ear when the long, swept-back
// ear would fold over itself. Leave ordinary pairs on the surface solver.
export function earFit(g:Glb,input:Part,goal:Part,a:Anatomy,b:Anatomy,from:MapData,to:MapData,total:number){
  const h=2*to.cy*to.head.unit,src=2*from.cy*from.head.unit;
  if(g.doc.meshes.some((m:any)=>m.name==='SF3D_Ears'))return;
  for(const side of ['L','R']){
    const name=side+'.ear.tip';
    const old=from.marks.find(m=>m.name===name),tip=to.marks.find(m=>m.name===name);
    if(!old||!tip)return;
    const p=a.local(new Vector3(...old.xyz)),q=b.local(new Vector3(...tip.xyz));
    const x=Math.abs(q.x)/h,y=(1-q.y)/h;
    if(x<.33||x>.43||y<.43||y>.585||Math.abs(q.z/h-.051)>.08||
      Math.abs(p.x)/src<1.5*x||p.z/src>-.10)return;
  }
  const skin=g.doc.nodes.find((n:any)=>n.mesh===input.mesh)?.skin;
  const slot=g.doc.skins?.[skin]?.joints.findIndex((i:number)=>/(^|:|mixamorig\d*|[._ -])head(0?1)?$/i.test(g.doc.nodes[i].name??''));
  if(!(slot>=0))return;
  const make=earShell(goal,a,b,h);
  if(!make||total+make.count>600000)return;
  const pr=g.doc.meshes[input.mesh].primitives[input.part],id=pr.attributes.TEXCOORD_0;
  const acc=g.doc.accessors[id],mat=g.doc.materials?.[pr.material];
  const maps=[mat?.pbrMetallicRoughness?.baseColorTexture,mat?.pbrMetallicRoughness?.metallicRoughnessTexture,
    mat?.occlusionTexture,mat?.emissiveTexture].filter(Boolean);
  if(maps.some(item=>item.texCoord||item.extensions?.KHR_texture_transform))return;
  const coords=acc?.componentType===5126&&!acc.sparse&&acc.count===input.points.length/3?g.read(id,2):undefined;
  const charts=coords?[-1,1].map(side=>chart(input,a,src,coords,side)):[];
  if(maps.length&&(!charts[0]||!charts[1]))return;
  const inv=input.matrix.clone().invert();
  return (...args:Parameters<typeof make>)=>{
    const mesh=make(...args);
    if(!mesh)return;
    const uv=charts[0]&&charts[1]?new Float32Array(mesh.start.length/3*2):undefined;
    const v=new Vector3();
    for(let j=0;j<mesh.start.length;j+=3){
      if(uv){
        a.local(v.fromArray(mesh.end,j));
        const chart=charts[v.x>0?1:0]!;
        uv[2*j/3]=chart.x+chart.r*(v.z/h-.051)/.24;
        uv[2*j/3+1]=chart.y+chart.r*((1-v.y)/h-.55)/.335;
      }
      for(const row of [mesh.start,mesh.end])v.fromArray(row,j).applyMatrix4(inv).toArray(row,j);
    }
    return {...mesh,uv,skin,slot,material:pr.material} as EarData;
  };
}

//#GPT: reuse the source colour but do not paint the old cartilage normals over the new ear.
export function addEars(g:Glb,data:EarData,key:string,t?:number){
  let material=data.material;
  if(material!==undefined){
    const skin={...g.doc.materials[material],name:'SF3D_EarSkin'};
    delete skin.normalTexture;
    material=g.doc.materials.push(skin)-1;
  }
  addAttachment(g,data,key,t,'SF3D_Ears',material,data.uv);
}

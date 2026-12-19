import type { readRig } from './evolutionRig';

type Rig=ReturnType<typeof readRig>;
type Write=(data:Float32Array|Uint16Array|Uint32Array,dim:number)=>number;

//#GPT: keep covered triangles on the original animated skeleton. Only the closed
// shirt and wool trousers cover these patches. Shorter garments must opt in separately.
export function splitCoverage(rig:Rig,pilot:Float32Array,items:Set<string>,
  linings:Map<string,Float32Array>,write:Write) {
  const {json}=rig,body=json.meshes[0],skin=body.primitives[0];
  const shirt=items.has('undercloth_shirt'),pants=items.has('trousers_wool');
  if(!shirt && !pants) return;
  const triangles=rig.indices(json.accessors[skin.indices]);
  const keep:number[]=[],waist:number[]=[],chest:number[]=[];
  for(let i=0;i<triangles.length;i+=3) {
    const a=triangles[i],b=triangles[i+1],c=triangles[i+2];
    const x=Math.abs(pilot[a*3]+pilot[b*3]+pilot[c*3])/3;
    const y=(pilot[a*3+1]+pilot[b*3+1]+pilot[c*3+1])/3;
    const inSleeve=y>=.548 && x<.283 && y<(x>.065 ? .813 : .772);
    const inSeat=y>.36 && y<.548;
    (shirt && inSleeve ? chest : pants && inSeat ? waist : keep).push(a,b,c);
  }
  skin.indices=write(new Uint32Array(keep),1);
  function patch(id:string,faces:number[]) {
    if(!faces.length) return;
    // Compact the hidden section. Preserve the precise UV seam, position deltas,
    // normal deltas and both sets of four weights on every shared boundary vertex.
    const map=new Map<number,number>();
    const local=Uint32Array.from(faces,i=>{
      if(!map.has(i)) map.set(i,map.size);
      return map.get(i)!;
    });
    function copy(src:ArrayLike<number>,n:number,joints=false) {
      const out=joints?new Uint16Array(map.size*n):new Float32Array(map.size*n);
      for(const [from,to] of map)
        for(let d=0;d<n;d++) out[to*n+d]=src[from*n+d];
      return write(out,n);
    }
    const attributes:Record<string,number>={};
    for(const [key,accessor] of Object.entries<number>(skin.attributes)) {
      const acc=json.accessors[accessor],n=Number(acc.type.slice(-1));
      const joints=key.startsWith('JOINTS_');
      if(!joints && acc.componentType!==5126) throw Error('Unsupported body attribute '+key);
      attributes[key]=copy(joints?rig.indices(acc,acc.count*n):rig.floats(accessor,n),n,joints);
    }
    const names:string[]=body.extras.targetNames;
    const targets=names.map((key,i)=>{
      const extra=linings.get(key);
      if(extra) return {POSITION:copy(extra,3)};
      const target:Record<string,number>={};
      for(const [semantic,index] of Object.entries<number>(skin.targets[i]))
        target[semantic]=copy(rig.floats(index),3);
      return target;
    });
    const name='covered_by_'+id;
    const primitive={attributes,indices:write(local,1),material:skin.material,targets};
    const mesh=json.meshes.push({name,primitives:[primitive],weights:body.weights,extras:{targetNames:names}})-1;
    const node=json.nodes.push({name,skin:0,mesh})-1;
    json.nodes[json.scenes[0].nodes[0]].children.push(node);
  }
  patch('trousers_wool',waist);
  patch('undercloth_shirt',chest);
}

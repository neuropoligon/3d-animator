import { reachPresets } from '../components/longArms';
import { bindHeight } from '../components/chitinSkin';
import { chitinRelief, giantRelief } from '../components/giantRelief';
import { giantRelax } from '../components/giantRelax';
import { Matrix4, Quaternion, Vector3 } from 'three';
import { defaults, fields as humanFields, limits as humanLimits, maxHeight, proportionField, resizeSkeleton, reshapeSurface,
  surfaceNormals, type FieldMap, type Proportions } from '../components/humanProportions';
import { bases, fantasyField, fantasyFields, fantasyLimits } from '../components/fantasyProportions';
import { footSupport } from '../components/footSupport';
import { pack } from './faceShape';

//#GPT: sample the constructor's growth curves once per cm. After factoring out scale,
// each displacement is linear, including the interaction of limb length with height.
function parameters(size:Proportions) {
  const fields=size.species?fantasyFields:humanFields;
  const limits=fantasyLimits;
  const rest=size.species ? bases[size.species] : defaults;
  const min=rest.height-limits.height, max=size.species?300:maxHeight;
  const make=size.species?fantasyField:proportionField;
  const basis=fields.map(k=>make({...rest,[k]:k==='height'?max:limits[k]}));
  function components(m:FieldMap) {
    const growth=m.factors[0]/basis[0].factors[0];
    const weights=m.factors.map((v,i)=>i===0?growth:(v-growth*basis[0].factors[i])/basis[i].factors[i]);
    return [1/m.scale,...weights,m.factors[fields.indexOf('legs')]];
  }
  const curves=[];
  for(let height=min;height<=max;height++) {
    const zero=components(make({...rest,height}));
    const steps=fields.slice(1).map((k,i)=>{
      const sample=components(make({...rest,height,[k]:limits[k]}));
      return [0,i+2,zero.length-1].map(j=>(sample[j]-zero[j])/limits[k]);
    });
    curves.push({zero,steps});
  }
  const giant=size.species==='goblin' ? components(fantasyField(reachPresets.giantForm)).slice(1,-1) : null;
  return {basis,curves,min,max,rest,fields,limits,giant};
}

//#GPT: separate the plated skin from giant × muscle to support gradual shedding.
// The GLB keeps its original animation axes. The runtime updates per-instance skin binds.
export function godotRig(source:ArrayBuffer,size:Proportions) {
  const {basis,curves,min,max,rest:base,fields,limits,giant}=parameters(size);
  const length=new DataView(source).getUint32(12,true);
  const json=JSON.parse(new TextDecoder().decode(new Uint8Array(source,20,length)));
  const chunks=[new Uint8Array(source,28+length)];
  let bytes=chunks[0].length;
  function data(id:number,width=3) {
    const a=json.accessors[id],view=json.bufferViews[a.bufferView];
    if(view.byteStride) throw Error('Unsupported rig stride');
    return [a,28+length+(view.byteOffset??0)+(a.byteOffset??0),a.count*width] as const;
  }
  function floats(id:number,width=3) {
    const [,at,count]=data(id,width);
    return new Float32Array(source,at,count);
  }
  function ints(id:number,width=1) {
    const [a,at,count]=data(id,width);
    const Index=a.componentType===5121?Uint8Array:a.componentType===5123?Uint16Array:Uint32Array;
    return new Index(source,at,count);
  }
  function append(values:Float32Array) {
    const bufferView=json.bufferViews.push({buffer:0,byteOffset:bytes,byteLength:values.byteLength,target:34962})-1;
    chunks.push(new Uint8Array(values.buffer as ArrayBuffer));bytes+=values.byteLength;
    const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
    for(let i=0;i<values.length;i++) {
      const k=i%3;
      min[k]=Math.min(min[k],values[i]);max[k]=Math.max(max[k],values[i]);
    }
    return json.accessors.push({bufferView,componentType:5126,count:values.length/3,type:'VEC3',min,max})-1;
  }
  const skin=json.skins[0], ids:number[]=skin.joints;
  const matrices=floats(skin.inverseBindMatrices,16);
  const nodes=ids.map(id=>json.nodes[id]);
  const names:string[]=nodes.map(n=>n.name.replaceAll(':','_'));
  const parents=ids.map(id=>nodes.findIndex(n=>n.children?.includes(id)));
  const rest=nodes.map(n=>new Vector3().fromArray(n.translation));
  const inverses=nodes.map((_,i)=>new Matrix4().fromArray(matrices,16*i));
  const body=json.meshes[0].primitives[0].attributes;
  const support=footSupport({inverses,parents,rest},{
    positions:floats(body.POSITION),joints:ints(body.JOINTS_0,4),weights:floats(body.WEIGHTS_0,4)
  },!!size.species);
  const rigs=basis.map(f=>resizeSkeleton(inverses,parents,f));
  const shifts=rigs.map(rig=>rig.local.map((v,i)=>v.clone().sub(rest[i]).toArray()));
  const lifts=rigs.map((rig,i)=>support(basis[i],rig.local,rig.inverse));
  const tracks:Record<string,unknown>={};
  for(const clip of json.animations) {
    // Drop the solver's constant shoulder translations. Rest lengths now follow the sliders.
    clip.channels=clip.channels.filter((c:any)=>c.target.path!=='translation' || c.target.node===ids[0]);
    const rotations=nodes.map(n=>new Quaternion().fromArray(n.rotation));
    const input=clip.samplers[0].input, times=Array.from(floats(input,1));
    const turns:Array<[number,Float32Array]>=[];
    for(const c of clip.channels) {
      if(c.target.path!=='rotation') continue;
      const s=clip.samplers[c.sampler];
      if(s.input!==input) throw Error('Expected aligned rotation keys');
      turns.push([ids.indexOf(c.target.node),floats(s.output,4)]);
    }
    const heights=times.map((_,k)=>{
      for(const [i,track] of turns) rotations[i].fromArray(track,4*k);
      return lifts.map(lift=>lift(rotations));
    });
    // The editor's animation optimizer can remove keys at a direction reversal.
    // Keep the four calibration takes at the same sample times as their sole offsets.
    const root=clip.channels.find((c:any)=>c.target.path==='translation');
    const pelvis=Array.from(floats(clip.samplers[root.sampler].output));
    const turnsByName=Object.fromEntries(turns.map(([i,track])=>[names[i],Array.from(track)]));
    tracks[clip.name]={times,heights,pelvis,rotations:turnsByName};
  }
  const correctives:Record<string,[string,number]>={};
  for(const mesh of json.meshes) {
    mesh.extras??={};
    const keys:string[]=mesh.extras.targetNames??=[];
    mesh.weights??=[];
    const reliefNormals=new Map<number,Float32Array>();
    const pairs=new Map<string,(Float32Array|null)[]>();
    for(const [part,pr] of mesh.primitives.entries()) {
      const pos=floats(pr.attributes.POSITION), normal=floats(pr.attributes.NORMAL);
      const index=ints(pr.indices), original=surfaceNormals(pos,index);
      pr.targets??=[];
      // Subtract the normals already supplied by all size and build targets.
      const fit=giant && giantRelief(pos.length);
      const muscleId=pr.targets[keys.indexOf('muscle')]?.NORMAL;
      const combined=fit && muscleId!==undefined ? normal.slice() : null;
      if(combined) {
        const muscle=floats(muscleId);
        for(let j=0;j<combined.length;j++) combined[j]+=muscle[j];
      }
      for(const [i,map] of basis.entries()) {
        const points=new Float32Array(pos.length), normals=new Float32Array(pos.length);
        if(fields[i]==='chitin') {
          const shell=size.species==='goblin' && chitinRelief(pos.length);
          if(shell) {
            for(let j=0;j<points.length;j++) points[j]=shell.positions[j]*bindHeight;
            normals.set(shell.normals);
          }
          pr.targets.push({POSITION:append(points),NORMAL:append(normals)});
          continue;
        }
        reshapeSurface(map,pos,normal,index,original,points,normals);
        // Keep the bulk and joint offsets together on the pilot at extreme sizes.
        if(size.species) for(const key of ['lean','full','muscle']) {
          const id=pr.targets[keys.indexOf(key)]?.POSITION;
          if(id===undefined || json.accessors[id].sparse) continue;
          const delta=floats(id), correction=new Float32Array(pos.length);
          const v=new Vector3(),tmp=new Vector3();
          const relax=size.species==='goblin' && fields[i]==='giant' && key==='muscle' ?
            giantRelax(pos,delta,index) : null;
          let peak=0;
          for(let j=0;j<pos.length;j+=3) {
            if(!relax && !(delta[j]||delta[j+1]||delta[j+2])) continue;
            v.fromArray(pos,j).add(tmp.fromArray(delta,j));
            map.move(v).sub(tmp).sub(tmp.fromArray(points,j));
            if(relax) v.add(tmp.fromArray(relax,j));
            v.toArray(correction,j);
            peak=Math.max(peak,v.lengthSq());
          }
          if(peak<.0005**2) continue;
          const name='fit_'+key+'_'+fields[i];
          if(!pairs.has(name)) pairs.set(name,Array(mesh.primitives.length).fill(null));
          pairs.get(name)![part]=correction;
          correctives[name]=[key,i];
        }
        for(let j=0;j<pos.length;j++) {points[j]-=pos[j];normals[j]-=normal[j];}
        if(combined && giant)
          for(let j=0;j<combined.length;j++) combined[j]+=giant[i]*normals[j];
        pr.targets.push({POSITION:append(points),NORMAL:append(normals)});
      }
      if(combined && fit) {
        for(let j=0;j<combined.length;j++) combined[j]=fit.normals[j]-fit.weights[j]*combined[j];
        reliefNormals.set(part,combined);
      }
    }
    for(const k of fields) {keys.push('size_'+k);mesh.weights.push(0);}
    for(const [key,list] of pairs) {
      keys.push(key);mesh.weights.push(0);
      for(const [i,pr] of mesh.primitives.entries()) {
        const values=list[i]??new Float32Array(floats(pr.attributes.POSITION).length);
        const shade=key==='fit_muscle_giant' && reliefNormals.get(i);
        pr.targets.push(shade ? {POSITION:append(values),NORMAL:append(shade)} : {POSITION:append(values)});
      }
    }
  }
  const binary=new Uint8Array(bytes+8);
  new Uint32Array(binary.buffer,0,2).set([bytes,0x004e4942]);
  let cursor=8;
  for(const chunk of chunks) {binary.set(chunk,cursor);cursor+=chunk.length;}
  json.buffers[0].byteLength=bytes;
  const config={version:1,species:size.species??'human',fields,limits:size.species?limits:humanLimits,base,min,max,curves,names,shifts,tracks,correctives};
  return {model:pack(json,binary),config};
}

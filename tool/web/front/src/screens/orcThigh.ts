import { readRig } from './evolutionRig';

//#GPT: adjust the in-memory GLB before preview, resizing or animation export.
// The same raw file is also loaded independently by the paired Godot exporter.
export function fitOrcRig(bytes:ArrayBuffer) {
  const rig=readRig(bytes),{json}=rig;
  const a=json.meshes[0].primitives[0].attributes,acc=json.accessors[a.JOINTS_0];
  const palette=json.skins[0].joints.map((i:number)=>json.nodes[i].name);
  supportThigh(rig.floats(a.POSITION),rig.indices(acc,acc.count*4),rig.floats(a.WEIGHTS_0,4),palette);
  return bytes;
}

const smooth=(a:number,b:number,x:number)=>{
  const t=Math.max(0,Math.min(1,(x-a)/(b-a)));
  return t*t*(3-2*t);
};

//#GPT: keep the front and lateral quadriceps with the femur through deep
// flexion. Blend into the pelvis near the crease, without moving the knee,
// inner groin or the waistband. Coordinates are in the one-metre orc bind pose.
function supportThigh(pos:Float32Array,bones:Uint8Array|Uint16Array|Uint32Array,
  weights:Float32Array,palette:string[]) {
  const legs=['LeftUpLeg','RightUpLeg'].map(key=>palette.findIndex(name=>name.split(/[:_]/).pop()===key));
  const pelvis=palette.findIndex(name=>name.split(/[:_]/).pop()==='Hips');
  if(pelvis<0 || legs.includes(-1)) throw Error('Orc thigh joint missing');
  for(let i=0,k=0;i<pos.length;i+=3,k+=4) {
    const x=pos[i],a=Math.abs(x),y=pos[i+1],z=pos[i+2];
    if(y<=.322 || y>=.525) continue;
    const mask=smooth(.322,.36,y)*(1-smooth(.482,.525,y))*smooth(.028,.073,a)*
      smooth(-.054,.024,z+.018*smooth(.087,.144,a));
    if(!mask) continue;
    const thigh=legs[x>0?0:1];
    let slot=-1,sum=0,hip=-1,weakest=k;
    for(let b=k;b<k+4;b++) {
      if(bones[b]===thigh) slot=b;
      if(bones[b]===pelvis) hip=b;
      if(weights[b]<weights[weakest]) weakest=b;
      sum+=weights[b];
    }
    if(slot<0 || !sum) continue;
    const target=.968-.174*smooth(.328,.424,y)-.56*smooth(.468,.534,y);
    const add=(target*sum-weights[slot])*mask;
    if(add<0) {
      if(hip<0) {
        if(weights[weakest]>.001) continue;
        hip=weakest;
        bones[hip]=pelvis;
      }
      weights[hip]-=add;
      weights[slot]+=add;
    } else if(add>0) {
      const ratio=1-add/(sum-weights[slot]);
      for(let b=k;b<k+4;b++) if(b!==slot) weights[b]*=ratio;
      weights[slot]+=add;
    }
  }
}

import { zipSync, strToU8 } from 'fflate';
import { fileUrl } from '../api';
import { chitinAtlas } from '../components/chitinSkin';
import { reachPresets } from '../components/longArms';
import { bases } from '../components/fantasyProportions';
import { exportFantasy } from './exportFantasy';
import { clipUrl } from './useOrcBody';
import type { GodotInput } from './GodotExport';
import { shapeFace } from './faceShape';
import { insertKit } from './insertKit';
import { orcKit } from './orcIdentity';
import type { WearItem } from './wearCatalog';
import { addEquipment } from './evolutionWear';
import { fitOrcRig } from './orcThigh';
import { evolutionRig } from './evolutionRig';
import { godotRig } from './godotRig';

const templates=import.meta.glob<string>([
  '../../../../godot/character_lab/*.{gd,tscn,godot,md}',
  '../../../../godot/sf3d_*arm_clearance.gd',
],{query:'?raw',import:'default',eager:true});

//#GPT: use the registered pilot pair for evolution. The two sets of build morphs
// and skeleton frames must come from the same topology as the original fit.
async function pairedRig(input:GodotInput,gear:WearItem[]) {
  const {workDir,portrait:{face,kit}}=input;
  async function load(url:string) {
    const response=await fetch(url);
    if(!response.ok) throw Error(String(response.status));
    return response.arrayBuffer();
  }
  const [pilot,orc,fit,gClips,oClips]=await Promise.all([
    load('/api/char/body.glb'),load(fileUrl(workDir+'/body_morph/orc/evolved.glb')),
    load(fileUrl(workDir+'/body_morph/orc/evolution.glb')),
    load(clipUrl(workDir,'goblin')),load(clipUrl(workDir,'orc')),
  ]);
  // Apply the permanent face before generating the independent size bases.
  const source=kit ? insertKit(pilot,kit) : pilot;
  fitOrcRig(orc);
  const target=kit ? insertKit(orc,orcKit(kit)) : orc;
  const sculpt=Object.values(face).some(Boolean);
  const fixed=Object.fromEntries(Object.entries(input.morphs).filter(([k,v])=>
    v && !(k in input.build) && !k.startsWith('ref_')));
  const g=godotRig(exportFantasy(sculpt?shapeFace(source,face):source,fixed,bases.goblin,gClips,true),bases.goblin);
  const o=godotRig(exportFantasy(sculpt?shapeFace(target,face,true):target,{},bases.orc,oClips,true),bases.orc);
  const pair=evolutionRig(g,o,fit);
  if(gear.length) {
    const items=await Promise.all(gear.map(async item=>{
      try { return {...item,bytes:await load(fileUrl(item.path,item.version))}; }
      catch {throw Error(item.id);}
    }));
    pair.model=addEquipment(pair.model,items);
  }
  return pair;
}

//#GPT: freeze the current face kit, keep body and proportions editable on the original rig.
async function standalone(input:GodotInput) {
  const {size,workDir}=input;
  const location=size.species ? clipUrl(workDir,size.species)
    : fileUrl(workDir+'/body_morph/human/male_motion.glb');
  const response=await fetch(location);
  if(!response.ok) throw Error(String(response.status));
  const motion=await response.arrayBuffer();
  const source=size.species ? exportFantasy(await input.source(),{},bases[size.species],motion,true) : motion;
  return godotRig(source,size);
}

//#GPT: ship both skin maps for a continuous transition on the goblin endpoint.
export async function godotPackage(input:GodotInput,t:(key:string)=>string,paired=false,gear:WearItem[]=[]) {
  const {size,build,morphs}=input;
  const key=size.species??'human';
  const file=paired?'evolution':key;
  const {model,config}=paired ? await pairedRig(input,gear) : await standalone(input);
  const fixed=!paired && key==='goblin' ? Object.fromEntries(Object.entries(morphs)
    .filter(([name,v])=>v && !(name in build) && !name.startsWith('ref_'))) : {};
  const reference=key==='goblin'?Object.keys(morphs).find(k=>k.startsWith('ref_') && morphs[k]>0):undefined;
  const initial=reference ? {...size,lean:0,full:0,muscle:0,reference:morphs[reference]*100} : {...size,...build};
  const labels:Record<string,string>={};
  for(const name of ['rest','save','load','saved','loaded','fail','folder','empty','start','reset','camera',
    'bracer_leather','cuirass_leather','evolution','to_goblin','to_orc','stop','rotate','loading','reference','build','lab','cm','title']) labels[name]=t('web.lab_'+name);
  labels.face=t('web.faceLab_face');
  for(const name of ['pause','resume','Walk','Run','Punch','Squat']) labels[name]=t('web.orc_'+name);
  for(const name of ['orc','goblin','human','full','lean','muscle']) labels[name]=t('web.body_'+name);
  for(const name of config.fields) labels[name]=t('web.prop_'+name);
  const reach=paired || key==='goblin' ? reachPresets : undefined;
  if(reach) for(const name of Object.keys(reach)) labels[name]=t('web.prop_'+name);
  const files:Record<string,Uint8Array>={};
  for(const [path,content] of Object.entries(templates)) files[path.split('/').pop()!]=strToU8(content);
  if(!files['project.godot'] || !files['character.gd']) throw Error('Missing Godot templates');
  files['lab.json']=strToU8(JSON.stringify({labels,models:[key]}));
  const identity=paired ? {face:input.portrait.face,parts:input.portrait.params} : undefined;
  const wardrobe=paired ? Object.fromEntries(gear.map(r=>[r.id,{region:r.region,label:r.label}])) : undefined;
  files[file+'.json']=strToU8(JSON.stringify({...config,initial,fixed,reference,identity,wardrobe,reach}));
  if(reach) files['chitin.jpg']=await chitinAtlas();
  files[file+'.glb']=new Uint8Array(model);
  const bytes=zipSync(files,{level:1});
  return bytes.buffer as ArrayBuffer;
}

import type { MadeRow } from './EquipSteps';

export type Region='forearm'|'torso'|'legs'|'foot'|'head'|'garment'|'fitted';
export interface WearItem {id:string; path:string; label:string; region:Region; version:number}
const labels:Record<string,string>={
  bracer_leather:'bracer_leather',cuirass_leather:'cuirass_leather',undercloth_shirt:'shirt',
  undercloth_coif:'coif',trousers_wool:'wool',footwear_leather_shoe:'shoes',
};

//#GPT: the fitting room owns the list and the fitted GLBs. Only read wearable layers
// in the pilot folders. Rigid weapons and accessories keep their own attachment logic.
export function wearItems(rows:MadeRow[],t:(key:string)=>string) {
  const result:WearItem[]=[];
  for(const row of rows) {
    const {item:id,piece,style}=row;
    if(!piece || !row.glb || row.canFit===false || !/^[a-zA-Z0-9_-]+$/.test(id)) continue;
    if(!/\/archer_wiry_1\/(clothes|armor)\/[^/]+\.glb$/i.test(row.glb.replaceAll('\\','/'))) continue;
    if(['weapon','sheath','shield','beard','hair','brows','lashes','cloak'].includes(piece)) continue;
    const region:Region=piece==='footwear'?'foot':piece==='bracer'?'forearm':
      piece==='cuirass'?'torso':piece==='trousers'?'legs':
      /coif|hood|helmet/.test(piece+' '+style)?'head':
      /undercloth|tunic|vest|hauberk|tabard/.test(piece)?'garment':'fitted';
    const label=Object.hasOwn(labels,id)?t('web.lab_'+labels[id]):row.label;
    result.push({id,path:row.glb,region,version:row.when,label});
  }
  const duplicates=result.filter(r=>result.some(other=>other!==r && other.label===r.label));
  for(const r of duplicates) r.label+=' · '+r.id;
  return result;
}

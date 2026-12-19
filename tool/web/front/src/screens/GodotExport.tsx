import { Button, Checkbox, Group, Stack, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { get } from '../api';
import { wearItems, type WearItem } from './wearCatalog';
import type { Made } from './EquipSteps';
import { useT } from '../i18n';
import type { Proportions } from '../components/humanProportions';
import type { Face } from './faceShape';
import type { Kit } from './insertKit';
import type { Parts } from './PartFields';
import { download } from './useOrcBody';

export interface GodotInput {
  workDir:string;
  portrait:{face:Face;kit?:Kit;params:Parts};
  exportDir:string;
  size:Proportions;
  build:{lean:number;full:number;muscle:number};
  source:()=>Promise<ArrayBuffer>;
  morphs:Record<string,number>;
}

//#GPT: keep the heavier project packager out of the viewer's initial bundle.
export function GodotExport({disabled,...input}:GodotInput & {disabled:boolean}) {
  const t=useT();
  const [gear,setGear]=useState(false);
  const [catalog,setCatalog]=useState<WearItem[]>();
  const [selected,setSelected]=useState(['bracer_leather','cuirass_leather']);
  const [revision,reload]=useState(0);
  const [loadError,setLoadError]=useState(false);
  const [busy,setBusy]=useState(false),[failed,setFailed]=useState('');
  const active=gear && !!input.size.species;
  useEffect(()=>{
    if(!active) return;
    let live=true;
    setLoadError(false);setCatalog(undefined);
    const rig=input.exportDir+'/character/archer_wiry_1/archer_wiry_1_landmarks_rigged.glb';
    get<Made>('/api/equip/made?rigged='+encodeURIComponent(rig))
      .then(data=>{if(live) setCatalog(wearItems(data.rows,t));})
      .catch(()=>{if(live) setLoadError(true);});
    return ()=>{live=false;};
  },[active,input.exportDir,revision,t]);
  const chosen=active ? catalog?.filter(r=>selected.includes(r.id))??[] : [];
  async function save(paired=false) {
    setFailed('');
    setBusy(true);
    try {
      const {godotPackage}=await import('./godotPackage');
      const archive=await godotPackage(input,t,paired,chosen);
      download(archive,paired?'sf3d_evolution_godot.zip':'sf3d_'+(input.size.species??'human')+'_godot.zip','application/zip');
    } catch(e) {
      console.error('SF3D Godot export',e);
      const item=chosen.find(row=>row.id===(e as Error)?.message);
      setFailed(item?t('web.lab_outfit_invalid',item.label):t('web.lab_error'));
    } finally {setBusy(false);}
  }
  return <>
    <Button loading={busy} disabled={disabled} onClick={()=>save()}>{t('web.lab_export')}</Button>
    {input.size.species && <>
      <Checkbox label={t('web.lab_gear')} checked={gear} onChange={event=>setGear(event.currentTarget.checked)} />
      {gear && <Stack gap="xs">
        <Text size="xs" c="dimmed">{t('web.lab_outfit_hint')}</Text>
        {loadError && <Text size="xs" c="red">{t('web.lab_outfit_error')}</Text>}
        {catalog?.length===0 && <Text size="xs">{t('web.lab_outfit_empty')}</Text>}
        {catalog?.map(r=><Checkbox size="xs" key={r.id} label={r.label} checked={selected.includes(r.id)}
          onChange={e=>setSelected(e.currentTarget.checked?[...selected,r.id]:selected.filter(id=>id!==r.id))}/>)}
        <Group gap={6}>
          {!!catalog?.length && <Button variant="subtle" size="compact-xs"
            onClick={()=>setSelected(chosen.length===catalog.length ? [] : catalog.map(r=>r.id))}>
            {t(chosen.length===catalog.length?'web.lab_outfit_clear':'web.lab_outfit_all')}
          </Button>}
          <Button size="compact-xs" variant="subtle" loading={!catalog && !loadError}
            onClick={()=>reload(v=>v+1)}>{t('web.lab_outfit_retry')}</Button>
        </Group>
      </Stack>}
      <Button variant="light" disabled={disabled || busy || (gear && !chosen.length)} onClick={()=>save(true)}>{t('web.lab_pair_export')}</Button>
      <Text size="xs" c="dimmed">{t('web.lab_pair_hint')}</Text>
    </>}
    {failed && <Text size="xs" c="red" role="alert">{failed}</Text>}
  </>;
}

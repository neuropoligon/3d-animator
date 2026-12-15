import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Checkbox, Group, Modal, Slider, Stack, Text } from '@mantine/core';
import { fileUrl, post } from '../api';
import { useT } from '../i18n';
import type { MadeRow } from './EquipSteps';
import { palette, zoneCanvas, type ZoneData } from './zoneCanvas';

//#GPT: keep unsaved strokes local, save against the exact fitted mesh and paint revision.
export default function ZoneEditor({rigged,row,close}:{rigged:string;row:MadeRow;close:()=>void}) {
  const t=useT(), host=useRef<HTMLDivElement>(null);
  const brush=useRef({role:3,radius:20,mirror:false,relief:false,angle:24});
  const [relief,setRelief]=useState(false),[angle,setAngle]=useState(24);
  const editor=useRef<ReturnType<typeof zoneCanvas>|null>(null);
  const [radius,setRadius]=useState(20), [role,setRole]=useState(3);
  const [data,setData]=useState<ZoneData>(), [error,setError]=useState('');
  const [count,setCount]=useState(0), [undo,setUndo]=useState(false), [saving,setSaving]=useState(false);
  const {item,glb}=row;
  useEffect(()=>{
    let cancelled=false;
    post<ZoneData>('/api/equip/action',{action:'zones_load',rigged,item}).then(d=>{
      if(cancelled)return;
      if(d.error||!host.current)throw Error();
      editor.current=zoneCanvas(host.current,fileUrl(glb,d.mesh),d,brush.current,
        (n,u)=>{setCount(n);setUndo(u);},()=>setData(d),()=>setError('web.zone_error'));
    }).catch(()=>{if(!cancelled)setError('web.zone_error');});
    return ()=>{cancelled=true;editor.current?.dispose();editor.current=null;};
  },[rigged,item,glb]);
  const [original,showOriginal]=useState(false),[busy,setBusy]=useState(false);
  const [empty,setEmpty]=useState(false);
  //#GPT: proposals are local until Save, with a texture-only view for comparison.
  async function suggest(){
    if(!editor.current||!data)return;
    setBusy(true);setEmpty(false);setError('');
    try {
      const result=await post<ZoneData>('/api/equip/action',
        {action:'zones_suggest',rigged,item,mesh:data.mesh,revision:data.revision});
      if(result.error)setError('web.zone_conflict');
      else setEmpty(!editor.current?.suggest(result.labels));
    } catch {setError('web.zone_error');} finally {setBusy(false);}
  }
  async function save(){
    if(!editor.current||!data)return;
    setSaving(true);
    try {
      const result=await post<{error?:string}>('/api/equip/action',
        {action:'zones_save',rigged,item,mesh:data.mesh,revision:data.revision,labels:editor.current.labels()});
      if(result.error)setError('web.zone_conflict');else close();
    } catch {setError('web.zone_error');} finally {setSaving(false);}
  }
  return <Modal opened size="xl" title={t('web.zone_title')+' · '+item}
    onClose={()=>{if(!saving&&(!undo||window.confirm(t('web.zone_discard'))))close();}}>
    <Stack gap="xs">
      <Group gap={6}>
        <Button size="xs" loading={busy} disabled={!data||saving||original} onClick={suggest}>{t('web.zone_guess')}</Button>
        {[1,2,3,4,0].map(i=><Button key={i} size="xs" color={palette[i]} autoContrast
          variant={role===i?'filled':'outline'} aria-pressed={role===i}
          onClick={()=>{brush.current.role=i;setRole(i);}}>{t('web.zone_'+i)}</Button>)}
      </Group>
      <Group gap="md">
        <Checkbox size="sm" label={t('web.zone_original')} disabled={!data||busy} checked={original}
          onChange={e=>{editor.current?.original(e.currentTarget.checked);showOriginal(e.currentTarget.checked);}}/>
        <Checkbox size="sm" label={t('web.zone_mirror')} onChange={e=>{brush.current.mirror=e.currentTarget.checked;}}/>
        <Checkbox size="sm" label={t('web.zone_relief')} checked={relief}
          onChange={e=>{brush.current.relief=e.currentTarget.checked;setRelief(e.currentTarget.checked);}}/>
        {relief&&<><Text size="xs">{t('web.zone_angle')} · {angle}°</Text>
          <Slider min={5} max={60} value={angle} thumbLabel={t('web.zone_angle')} style={{flex:1,minWidth:95}}
            onChange={v=>{brush.current.angle=v;setAngle(v);}}/></>}
      </Group>
      <Text size="xs">{t(relief?'web.zone_relief_tip':'web.zone_note')}</Text>
      {empty&&<Text size="xs" c="yellow">{t('web.zone_empty')}</Text>}
      {data?.stale&&<Alert color="yellow">{t('web.zone_stale')}</Alert>}
      {error&&<Alert color="red">{t(error)}</Alert>}
      <div ref={host} style={{height:'min(48vh,520px)',position:'relative',overflow:'hidden',borderRadius:8,
        background:'#232933',pointerEvents:saving||busy?'none':'auto'}}/>
      <Text size="xs" c="dimmed">{t('web.zone_help')}</Text>
      <Group>
        <Text size="sm">{t('web.zone_radius')} · {relief?3*radius:radius}</Text>
        <Slider style={{flex:1,minWidth:100}} min={3} max={80} thumbLabel={t('web.zone_radius')}
          value={radius} label={v=>String(relief?3*v:v)} onChange={v=>{brush.current.radius=v;setRadius(v);}}/>
        <Text size="sm">{data?t('web.zone_count',count):error?'':t('web.zone_loading')}</Text>
      </Group>
      <Group gap={6}>
        <Button size="xs" variant="default" disabled={!data} onClick={()=>editor.current?.reset()}>{t('web.zone_reset')}</Button>
        <Button size="xs" variant="default" disabled={!undo||saving||busy||original} onClick={()=>editor.current?.undo()}>{t('web.zone_undo')}</Button>
        <Button size="xs" variant="subtle" disabled={!count||saving||busy||original} onClick={()=>editor.current?.clear()}>{t('web.zone_clear')}</Button>
        <Button size="xs" ml="auto" variant="default" disabled={saving} onClick={()=>{if(!undo||window.confirm(t('web.zone_discard')))close();}}>{t('web.zone_cancel')}</Button>
        <Button size="xs" loading={saving} disabled={!data||!undo||busy} onClick={save}>{t('web.zone_save')}</Button>
      </Group>
    </Stack>
  </Modal>;
}

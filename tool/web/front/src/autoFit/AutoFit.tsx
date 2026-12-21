import {useEffect,useRef,useState} from 'react';
import {Button, Checkbox, FileButton, Group, SegmentedControl, Select, Slider, Stack, Text, Title} from '@mantine/core';
import {useT} from '../i18n';
import Viewer3D from '../components/Viewer3D';
import {download} from '../screens/useOrcBody';
import {weapons,type Weapon} from './weaponGrip';
import {useWeapon} from './useWeapon';
import {completeHands} from './handRig';
import {mixamoMotion} from './mixamoMotion';
import {checkRig} from './rig';
import {Glb} from './glb';
import {FaceInspector} from './FaceInspector';
import {bake,morphFile,type Fit} from './convert';

type Asset={name:string;bytes:ArrayBuffer};
type Base='goblin'|'human'|'orc';
type Props={motionUrl:string;reference:(key:Base)=>Promise<ArrayBuffer>;label:string;current:()=>Promise<ArrayBuffer>;close:()=>void};

function useUrl(data?:ArrayBuffer) {
  const [url,setUrl]=useState<{data:ArrayBuffer;link:string}>();
  useEffect(()=>{
    if(!data) {setUrl(undefined);return;}
    const link=URL.createObjectURL(new Blob([data],{type:'model/gltf-binary'}));
    setUrl({data,link});
    return ()=>URL.revokeObjectURL(link);
  },[data]);
  return url && url.data===data?url.link:null;
}

//#GPT: face transfer runs in the same worker as the body fit. Changing
// modes invalidates the old export without reloading either source.
//#GPT: export the neutral morph with grounded preview clips.
// The worker receives private copies. Cancel on either input change so
// a slow fit can never replace a newer character or mutate the source GLB.
export default function AutoFit({label,current,close,reference,motionUrl}:Props) {
  const t=useT();
  const [source,setSource]=useState<Asset>();
  const [custom,setCustom]=useState(false);
  const [target,setTarget]=useState<Asset>();
  const [view,setView]=useState('source');
  const [fit,setFit]=useState<Fit>();
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [transfer,setTransfer]=useState(false);
  const [amount,setAmount]=useState(100);
  const [clip,setClip]=useState('-1');
  const [paused,setPaused]=useState(false);
  const [time,setTime]=useState(0);
  const worker=useRef<Worker|null>(null);
  const ticket=useRef(0);
  const initial=useRef(current);
  const [weapon,setWeapon]=useState<Weapon>();
  const ik=clip==='SpearWalk'||clip==='SpearThrust'||clip==='BowDraw';
  const motion=fit?.clips[Number(clip)];
  const canEquip=fit?.grip && !!motion && ['Grip','Walk','Run','Punch','Squat'].includes(motion);
  const selected=ik?(clip==='BowDraw'?'bow':'spear'):canEquip?weapon:undefined;
  const {held,failed}=useWeapon(source?.bytes,fit,amount*.01,selected,ik);
  const equipped=held?.equipped;
  const preview=view==='fit' && fit ? {fit,held:ik?undefined:held,value:amount*.01,
    equipped:!!equipped,clip:ik?equipped?.actions.indexOf(clip)??-1:Number(clip),paused,seek:time,time:setTime}:undefined;
  const url=useUrl(view==='target'?target?.bytes:preview?(equipped?.model??preview.fit.model):source?.bytes);
  function reset() {
    worker.current?.terminate();
    worker.current=null;
    setWeapon(undefined);setFit(undefined);setError('');setBusy(false);setClip('-1');setTime(0);setPaused(false);
  }
  //#GPT: failed face analysis leaves the body-only path available.
  function issue(code:string) {
    if(code==='features')return t('web.fmap_error');
    const [,side,kind]=/^([ab])_(.*)$/.exec(code)??['','',code];
    const reason=['pose','large','skin','rig','chain'].includes(kind)?kind:'format';
    return (side?t('web.mfit_'+side)+' · ':'')+t('web.mfit_'+reason);
  }
  async function load(isBase:boolean,file?:File,builtin?:Base) {
    const id=++ticket.current;
    reset();
    setBusy(true);
    setView(isBase?'source':'target');
    if(isBase) setSource(undefined);else setTarget(undefined);
    try {
      if(file&&file.size>256*1024*1024) throw Error('large');
      let bytes=await (file?file.arrayBuffer():builtin?reference(builtin):initial.current());
      if(file?.name.toLowerCase().endsWith('.fbx')) bytes=await (await import('./fbx')).fbx(bytes);
      if(ticket.current!==id) return;
      checkRig(new Glb(bytes));
      if(isBase && file) bytes=completeHands(bytes);
      if(isBase && file?.name.toLowerCase().endsWith('.fbx')) {
        try {bytes=await mixamoMotion(bytes,motionUrl);}
        catch(e) {console.warn('SF3D: demo motion unavailable',e);}
        if(ticket.current!==id) return;
      }
      if(isBase) setCustom(!!file);
      (isBase?setSource:setTarget)({bytes,name:file?.name??(builtin?t("web.body_"+builtin):label)});
    } catch(e) {
      if(ticket.current===id) setError(issue((isBase?'a_':'b_')+(e instanceof Error?e.message:'format')));
    } finally {if(ticket.current===id) setBusy(false);}
  }
  useEffect(()=>{
    void load(true);
    return ()=>{ticket.current++;worker.current?.terminate();};
  },[]);
  //#GPT: pass the selected mode explicitly so previous fits keep their defaults.
  function run() {
    if(!source || !target) return;
    reset();
    setBusy(true);
    const task=new Worker(new URL('./fit.worker.ts',import.meta.url),{type:'module'});
    worker.current=task;
    function done(result?:Fit,message='format') {
      if(worker.current!==task) return;
      worker.current=null;task.terminate();setBusy(false);
      if(result) {
        setFit(result);setView('fit');setAmount(100);
        console.info('SF3D fit',result.vertices,result.shifts.length,result.first,result.folds,{fingers:result.fingers,creases:result.creases,patches:result.patches,ratios:result.ratios});
      } else setError(issue(message));
    }
    task.onmessage=({data})=>done(data.fit,data.error);
    task.onerror=()=>done();
    task.postMessage({source:source.bytes,target:target.bytes,transfer});
  }
  function save() {
    if(!source||!fit) return;
    if(equipped) return download(equipped.model,'fitted_'+amount+'_'+selected+'_ik.glb');
    try {download(bake(source.bytes,fit,amount*.01,held?.asset.handle),'fitted_'+amount+(selected?'_'+selected:'')+'.glb');}
    catch(e) {console.warn(e);setError(issue('format'));}
  }
  return <div className="work" style={{gridTemplateColumns:'minmax(0, 1fr) clamp(285px, 28vw, 370px)'}}>
    <div style={{position:'relative',minHeight:0}}>
      <Viewer3D key={view} url={url} fitPreview={preview} empty={t('web.mfit_empty')}/>
    </div>
    <Stack p="sm" gap="sm" style={{minHeight:0,overflowY:'auto',background:'var(--panel)'}}>
      <Button variant="subtle" size="compact-sm" onClick={close}>{t('web.mfit_back')}</Button>
      <Title order={4}>{t('web.mfit_open')}</Title>
      <Text size="xs" c="dimmed">{t('web.mfit_hint')}</Text>
      {[source,target].map((asset,i)=><Stack key={i} gap={4}>
        <Group justify="space-between">
          <Text size="sm" fw={600}>{t(i?'web.mfit_target':'web.mfit_source')}</Text>
          {!i && custom && <Button variant="subtle" size="compact-xs" disabled={busy} onClick={()=>load(true)}>{label}</Button>}
        </Group>
        <FileButton accept=".glb,.fbx" onChange={file=>{if(file)void load(!i,file);}}>
          {props=><Button {...props} variant="default" disabled={busy} size="xs" title={asset?.name}>
            {asset?.name??t('web.mfit_pick')}
          </Button>}
        </FileButton>
        {i===1 && <Group grow gap={4}>
          {(['goblin','orc','human'] as const).map(k=><Button key={k} px={1} size="compact-xs"
            variant="light" disabled={busy} onClick={()=>load(false,undefined,k)}>{t('web.body_'+k)}</Button>)}
        </Group>}
      </Stack>)}
      <SegmentedControl size="xs" value={view} onChange={setView} data={[
        {value:'source',label:t('web.mfit_a'),disabled:!source},
        {value:'fit',label:t('web.mfit_result'),disabled:!fit},
        {value:'target',label:t('web.mfit_b'),disabled:!target}
      ]}/>
      <FaceInspector source={source} target={target} view={view}/>
      <Checkbox checked={transfer} disabled={busy} label={t('web.mfit_face')}
        onChange={e=>{setTransfer(e.currentTarget.checked);reset();setView('source');}}/>
      {fit?.face && <Text size="xs" c="dimmed">{t('web.mfit_face_stats',fit.face.landmarks,fit.face.samples)}</Text>}
      {!fit && <Button onClick={run} loading={busy} disabled={!source||!target}>{t('web.mfit_run')}</Button>}
      {busy && worker.current && <Button variant="default" onClick={()=>{reset();setView('source');}}>{t('web.mfit_stop')}</Button>}
      {error && <Text role="alert" c="red" size="sm">{error}</Text>}
      {fit && <>
        <Group justify="space-between">
          <Text fw={600} size="sm">{t('web.mfit_blend')}</Text>
          <Text ff="monospace" size="sm">{amount}%</Text>
        </Group>
        <Slider value={amount} thumbLabel={t('web.mfit_blend')} onChange={v=>{setView('fit');setAmount(v);}}/>
        {!!fit.clips.length && <Select label={t('web.mfit_clip')} allowDeselect={false} value={clip}
          onChange={id=>{setView('fit');setTime(0);setPaused(false);setClip(id??'-1');
            if(fit.grip && fit.clips[Number(id)]==='Grip' && !weapon) setWeapon('sword');}}
          data={[{value:'-1',label:t('web.mfit_rest')},...fit.clips.map((c,i)=>({value:String(i),label:c==='Grip'?t('web.mfit_grip'):c==='Fist'?t('web.mfit_fist'):c})),
            ...(fit.grip?['SpearThrust',...(fit.clips.includes('Walk')?['SpearWalk']:[]),'BowDraw']
              .map(value=>({value,label:t('web.mfit_'+value)})):[])]}/>}
        {canEquip && <Select label={t('web.mfit_weapon')} allowDeselect={false} value={weapon??'none'}
          onChange={v=>{setView('fit');setWeapon(weapons.find(w=>w===v));}}
          data={['none',...weapons].map(w=>({value:w,label:t('web.mfit_weapon_'+w)}))}/>}
        {selected && <Text size="xs" c={failed?'red':'dimmed'}>
          {failed?t('web.mfit_prop_error'):equipped?t('web.mfit_ik_export'):held?t('web.mfit_diameter',
            Math.round(2000*held.asset.handle.radius),t('web.mfit_'+held.asset.handle.side)):t('web.mfit_seating')}
        </Text>}
        {clip!=='-1' && view==='fit' && <Group wrap="nowrap">
          <Button size="compact-sm" variant="default" onClick={()=>setPaused(!paused)}>{t(paused?'web.orc_resume':'web.orc_pause')}</Button>
          <Slider style={{flex:1}} min={0} max={1} step={.001} value={time} thumbLabel={t('web.mfit_clip')}
            onChange={x=>{setTime(x);setPaused(true);}} label={null}/>
        </Group>}
        <Text size="xs">{t('web.mfit_stats',fit.vertices,fit.bones,fit.folds)}</Text>
        <Text size="xs" c="dimmed">{t('web.mfit_span',fit.a[1].toFixed(2),fit.b[1].toFixed(2))}</Text>
        {fit.folds>0 && <Text size="xs" c="orange">{t('web.mfit_folds')}</Text>}
        <Button onClick={save} disabled={!!selected&&!held}>{t('web.mfit_bake',amount)}</Button>
        <Button variant="default" onClick={()=>download(morphFile(fit),'body_morph.glb')}>{t('web.mfit_save')}</Button>
        <Text size="xs" c="dimmed">{t('web.mfit_export',fit.key)}</Text>
      </>}
    </Stack>
  </div>;
}

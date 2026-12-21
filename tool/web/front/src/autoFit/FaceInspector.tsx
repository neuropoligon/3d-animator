import {useEffect,useMemo,useRef,useState} from 'react';
import {Button,Group,Modal,SegmentedControl,SimpleGrid,Stack,Text} from '@mantine/core';
import {useT} from '../i18n';
import {download} from '../screens/useOrcBody';
import {colors,faceMap,faceData} from './faceMap';
import {paintFace,type FaceAnalysis,type Layer} from './facePaint';

type Asset={name:string;bytes:ArrayBuffer};
const views=[['front',0],['three',Math.PI*.25],['side',Math.PI*.5]] as const;

//#GPT: the inspection cameras share the original rest mesh and overlays.
// Never apply or export a deformation while reviewing landmarks.
function Camera({map,angle,layer,label}:{map:FaceAnalysis;angle:number;layer:Layer;label:string}) {
  const ref=useRef<HTMLCanvasElement>(null);
  useEffect(()=>{
    if(ref.current)paintFace(ref.current,map,angle,layer);
  },[map,angle,layer]);
  return <div style={{minWidth:0}}>
    <Text size="sm" ta="center" mb={6}>{label}</Text>
    <canvas aria-label={label} width={680} height={680} ref={ref} style={{width:'100%',display:'block',borderRadius:8}}/>
  </div>;
}

function Inspection({asset}:{asset:Asset}) {
  const t=useT(),[layer,setLayer]=useState<Layer>('marks');
  const map=useMemo(()=>{
    try {return faceMap(asset.bytes);}
    catch(e){console.warn('SF3D face analysis',e);return null;}
  },[asset]);
  if(!map) return <Text role="alert" c="orange">{t('web.fmap_error')}</Text>;
  function save() {
    if(!map) return;
    const bytes=new TextEncoder().encode(JSON.stringify(faceData(map,asset.name)));
    download(bytes.buffer,'face_map.json','application/json');
  }
  return <Stack gap="sm">
    <Group justify="space-between">
      <Text size="sm" fw={600}>{asset.name}</Text>
      <SegmentedControl size="xs" value={layer} onChange={v=>setLayer(v as Layer)}
        data={(['clean','marks','dense'] as const).map(value=>({value,label:t('web.fmap_'+value)}))}/>
    </Group>
    <SimpleGrid cols={{base:1,sm:3}} spacing="xs">
      {views.map(([key,angle])=><Camera key={key} map={map} angle={angle} label={t('web.fmap_'+key)} layer={layer}/>)}
    </SimpleGrid>
    {layer==='marks' && <Group gap="md">
      {Object.entries(colors).map(([key,color])=><Group key={key} gap={6}>
        <span style={{background:color,width:9,height:9,borderRadius:'50%'}}/>
        <Text size="xs">{t('web.fmap_'+key)}</Text>
      </Group>)}
    </Group>}
    <Text size="xs" c="dimmed">{t(layer==='dense'?'web.fmap_grid':'web.fmap_note')}</Text>
    <Group justify="space-between">
      <Text size="sm">{t('web.fmap_count',map.marks.length,map.dense.length)}</Text>
      <Button size="xs" variant="default" onClick={save}>{t('web.fmap_save')}</Button>
    </Group>
  </Stack>;
}

//#GPT: either asset can be inspected before the expensive body fit runs.
export function FaceInspector({source,target,view}:{source?:Asset;target?:Asset;view:string}) {
  const t=useT(),[selected,setSelected]=useState('');
  const asset=selected==='b'?target:source;
  return <>
    <Button size="xs" variant="default" disabled={!source&&!target}
      onClick={()=>setSelected((view==='target' && target) || !source?'b':'a')}>{t('web.fmap_title')}</Button>
    <Modal opened={!!selected} onClose={()=>setSelected('')} size="min(94vw, 1500px)" title={t('web.fmap_title')} centered>
      {selected && asset && <Stack gap="sm">
        {source && target && <SegmentedControl value={selected} onChange={setSelected} size="xs"
          data={['a','b'].map(value=>({value,label:t('web.mfit_'+value)}))}/>}
        <Inspection asset={asset}/>
      </Stack>}
    </Modal>
  </>;
}

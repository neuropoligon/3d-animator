import { Button, Group, Select, Slider, Stack } from '@mantine/core';
import { useEffect, useState } from 'react';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { AnimationClip } from 'three';
import { clipUrl } from './useOrcBody';
import type { Species } from '../components/humanProportions';
import { useT } from '../i18n';
import type { MotionPreview } from '../components/useMotionPreview';

const names = ['Walk','Run','Punch','Squat'];

//#GPT: each skeleton has its own clip set and rest pose.
export default function OrcMotion({workDir, change, species}:{
  species?:Species;
  workDir:string; change:(value:MotionPreview | null)=>void
}) {
  const t = useT();
  const [clips,setClips] = useState<AnimationClip[]>([]);
  const [name,setName] = useState('rest');
  const [paused,setPaused] = useState(false);
  const [time,setTime] = useState(0);
  useEffect(()=>{
    let live = true;
    new GLTFLoader().load(clipUrl(workDir,species), data=>{
      if(live) setClips(data.animations.filter(clip=>names.includes(clip.name)));
    },undefined,err=>console.warn('Motion preview',err));
    return ()=>{live=false; change(null);};
  },[workDir,change,species]);
  const clip = clips.find(c=>c.name===name);
  useEffect(()=>{
    change(clip ? {clip,paused,seek:time,onTime:setTime} : null);
  },[clip,paused,time,change]);
  if(!clips.length) return null;
  return <Stack gap="xs">
    <Select label={t('web.orc_test')} value={name} allowDeselect={false}
      data={['rest',...clips.map(c=>c.name)].map(value=>({value,label:t(!species && value==='rest'?'web.human_rest':'web.orc_'+value)}))}
      onChange={v=>{setName(v || 'rest');setPaused(false);setTime(0);}} />
    {clip && <Group wrap="nowrap">
      <Button size="xs" variant="default" onClick={()=>setPaused(v=>!v)}>
        {t(paused?'web.orc_resume':'web.orc_pause')}
      </Button>
      <Slider style={{flex:1}} min={0} max={clip.duration} step={.001} value={time}
        label={v=>v.toFixed(2)} thumbLabel={t('web.evolve_time')}
        onChange={v=>{setPaused(true);setTime(v);}} />
    </Group>}
  </Stack>;
}

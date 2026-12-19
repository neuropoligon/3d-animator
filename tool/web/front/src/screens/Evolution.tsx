import { Button, Group, Slider, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useT } from '../i18n';

//#GPT: sample the same two-second curve as the exported Evolution clip.
export function Evolution({url, ready, change}:{
  url:string, ready:boolean, change:(value:number)=>void
}) {
  const t = useT();
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    const start = performance.now();
    let frame = 0;
    const tick = (now:number) => {
      const elapsed = Math.max(0, Math.min(1, (now-start)/2000));
      setTime(elapsed);
      if (elapsed < 1) frame = requestAnimationFrame(tick);
      else setPlaying(false);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing]);
  useEffect(() => { change(time*time*(3-2*time)); }, [time,change]);
  return <>
    <Group justify="space-between">
      <Text size="sm">{t('web.evolve_time')}</Text>
      <Text size="sm" ff="monospace">{(time*2).toFixed(2)} / 2.00</Text>
    </Group>
    <Slider thumbLabel={t('web.evolve_time')} value={time} max={1} step={.005} disabled={!ready}
      label={null} onChange={v=>{setPlaying(false);setTime(v);}} />
    <Button disabled={!ready || playing} onClick={()=>setPlaying(true)}>{t('web.evolve_play')}</Button>
    <Text size="xs" c="dimmed">{t('web.evolve_hint')}</Text>
    <Button variant="default" component="a" download="evolution.glb" href={ready?url:undefined}
      disabled={!ready}>{t('web.body_save')}</Button>
  </>;
}

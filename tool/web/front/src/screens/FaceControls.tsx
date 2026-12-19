import { Button, Group, NumberInput, Slider, Stack, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useT } from '../i18n';
import { PartFields } from './PartFields';
import type { BuilderKit } from './useBuilderKit';
import { insertKit, type Kit } from './insertKit';
import TraitControls from './TraitControls';
import { neutral, shapeFace, type Face } from './faceShape';
import { fantasyField } from '../components/fantasyProportions';
import { colourChitin } from '../components/chitinSkin';
import { exportFantasy } from './exportFantasy';
import { download } from './useOrcBody';
import type { Proportions } from '../components/humanProportions';

const tests = ['blink', 'lookLeft', 'lookRight', 'open', 'smile', 'talk'] as const;
export type Pose = typeof tests[number] | 'rest';

//#GPT: test poses drive existing keys on all meshes. They are never added to the export.
export function useExpression(pose: Pose) {
  const [phase, setPhase] = useState(0);
  const [blink, setBlink] = useState(0);
  // //#GPT: follow the integrated eyelids' arc instead of cutting through the cornea midway.
  useEffect(() => {
    if (pose !== 'blink' && pose !== 'rest') { setBlink(0); return; }
    const goal = +(pose === 'blink');
    let raf = 0, last = performance.now();
    const start = last;
    function tick(now: number) {
      const step = Math.max(0, now-last)/155;
      last = now;
      setBlink(v => goal ? Math.min(1, v+step) : Math.max(0, v-step));
      if (now-start < 170) raf = requestAnimationFrame(tick);
    }
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [pose]);
  useEffect(() => {
    if (pose !== 'talk') return;
    const id = setInterval(() => setPhase(n => n+1), 65);
    return () => clearInterval(id);
  }, [pose]);
  const speak = pose === 'talk';
  return {
    eyeBlinkLeft: blink, eyeBlinkRight: blink,
    eyeBlinkLeft_arc: 4*blink*(1-blink), eyeBlinkRight_arc: 4*blink*(1-blink),
    jawOpen: speak ? .35+.31*Math.sin(phase*.82) : +(pose === 'open'),
    mouthSmileLeft: pose === 'smile' ? .85 : 0, mouthSmileRight: pose === 'smile' ? .85 : 0,
    mouthFunnel: speak ? .24+.22*Math.cos(phase*.59) : 0,
  };
}

const url = '/api/char/body.glb';

//#GPT: the viewer always keeps its original model. Build an independent GLB only when requested.
export function useFaceFile(face: Face, original: boolean, kit: Kit|undefined, size:Proportions) {
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState(false);
  const active = !original && (!!kit || Object.values(face).some(Boolean) || !fantasyField(size).neutral);
  //#GPT: reuse the selected eyes, teeth and face for both static and animated exports.
  async function source() {
    const response=await fetch(url);
    if(!response.ok) throw Error(String(response.status));
    const data=await response.arrayBuffer();
    const base=kit ? insertKit(data,kit) : data;
    return Object.values(face).some(Boolean) ? shapeFace(base,face) : base;
  }
  //#GPT: bake the selected shell into the static download.
  async function save(weights: Record<string, number>) {
    if (pending) return;
    setPending(true);
    setFailed(false);
    try {
      download(await colourChitin(exportFantasy(await source(),weights,size),size.chitin),'goblin_build.glb');
    } catch (error) {
      console.error(error);
      setFailed(true);
    } finally { setPending(false); }
  }
  return { url, source, failed: active && failed, save: active ? save : null, pending };
}

interface Props { parts: BuilderKit; face: Face; change: (face: Face) => void; pose: Pose; test: (pose: Pose) => void }

//#GPT: signed controls for proportions and a one-way soft-tissue age control.
export default function FaceControls({ face, change, pose, test, parts }: Props) {
  const t = useT();
  const [section, setSection] = useState('traits');
  return <Stack gap="sm">
    <Group gap={5}>
      {tests.map(key => <Button key={key} size="compact-xs" variant={pose === key ? 'filled' : 'default'}
        aria-pressed={pose === key} onClick={() => test(pose === key ? 'rest' : key)}>{t('web.faceLab_' + key)}</Button>)}
    </Group>
    <div>
      <Group justify="space-between" mb={5}>
        <Text size="sm" fw={600}>{t('web.ogre_level')}</Text>
        <Text size="xs" ff="monospace">{face.ogre}%</Text>
      </Group>
      <Slider thumbLabel={t('web.ogre_level')} value={face.ogre} label={null} onChange={v => {
        change({ ...face, ogre:v });
        parts.update({lowerTusks:v/100,canines:true});
      }} />
    </div>
    <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:4 }}>
      {(['traits','base','eyes','teeth'] as const).map((id,i) =>
        <Button key={id} size="compact-xs" variant={section === id ? 'filled' : 'default'}
          aria-pressed={section === id} onClick={() => { setSection(id); test(id === 'teeth' ? 'open' : 'rest'); }}>
          {t(['web.trait_section','web.trait_base','web.kit_eyes','web.kit_teeth'][i])}
        </Button>)}
    </div>
    {section === 'eyes' || section === 'teeth' ? <>
      <PartFields section={section} q={parts.params} set={patch => {
        test(pose); parts.update(patch);
      }} />
      {section === 'teeth' && <NumberInput size="xs" label={t('face.variant_random_seed')}
        value={parts.params.seed} min={0} step={1} allowDecimal={false} onChange={v => parts.update({seed:Number(v)||0})} />}
      <Button size="compact-xs" variant="subtle" onClick={() => parts.reset(section)}>
        {t(section === 'eyes' ? 'web.kit_restore_eyes' : 'web.kit_restore_teeth')}
      </Button>
    </> : section === 'traits' ? <TraitControls face={face} change={change} /> :
      (['eyeSize','spacing','tilt','jaw','mouth','age'] as const).map(key => {
      const label = t('web.faceLab_' + key);
      return <div key={key}>
        <Group justify="space-between" mb={4}>
          <Text size="sm">{label}</Text><Text ff="monospace" size="xs">{face[key]}%</Text>
        </Group>
        <Slider min={key === 'age' ? 0 : -100} max={100} thumbLabel={label} value={face[key]}
          onChange={v => change({ ...face, [key]: v })} label={null} />
      </div>;
    })}
    <Button size="compact-xs" variant="subtle" onClick={() => { change(neutral); parts.reset(); test('rest'); }}>{t('web.faceLab_clear')}</Button>
    <Text size="xs" c="dimmed">{t(section === 'traits' ? 'web.trait_hint' : section === 'base' ? 'web.faceLab_hint' : 'web.kit_note')}</Text>
  </Stack>;
}

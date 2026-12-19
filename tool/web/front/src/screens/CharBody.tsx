import { Button, Checkbox, Group, SegmentedControl, Select, Slider, Stack, Text, Title } from '@mantine/core';
import { useState } from 'react';
import { useT } from '../i18n';
import Viewer3D from '../components/Viewer3D';

import FaceControls, { useExpression, useFaceFile, type Pose } from './FaceControls';
import { useBuilderKit } from './useBuilderKit';
import { fileUrl } from '../api';
import { GodotExport } from './GodotExport';
import { Evolution } from './Evolution';
import OrcMotion from './OrcMotion';
import type { MotionPreview } from '../components/useMotionPreview';
import { defaults, type Proportions } from '../components/humanProportions';
import { reachPresets, type ReachKey } from '../components/longArms';
import { bases } from '../components/fantasyProportions';
import { HumanProportions } from './HumanProportions';
import { HumanPresets, humanWeights } from './HumanPresets';
import AutoFit from '../autoFit/AutoFit';
import { animatedBody, clipUrl, useBuildAsset, useAnimatedSave } from './useOrcBody';
import { neutral } from './faceShape';

const base = { lean: 0, full: 0, muscle: 0 };
const url = '/api/char/body.glb';

//#GPT: open the fitter with the current character, retaining all settings on return.
export default function CharBody({workDir,exportDir}:{workDir:string;exportDir:string}) {
  const [fitting,setFitting]=useState(false);
  const [motion,setMotion] = useState<MotionPreview|null>(null);
  const [subject,setSubject] = useState('goblin');
  const orc = subject==='orc', human = subject==='human', transition = subject==='clip';
  const {asset:orcAsset} = useBuildAsset(workDir,'orc');
  const {asset:man,failed} = useBuildAsset(workDir,'human',human);
  const motionSave = useAnimatedSave(workDir);
  const asset = human ? man : orcAsset;
  const [progress, setProgress] = useState(0);
  const [fitReady, setFitReady] = useState(false);
  const clip = fileUrl(workDir + '/body_morph/orc/evolution.glb');
  const [buildReady, setBuildReady] = useState(false);
  const t = useT();
  const [goblinBuild, setGoblinBuild] = useState(base);
  const [orcBuild, setOrcBuild] = useState(base);
  const [maleBuild, setMaleBuild] = useState(base);
  const [sizes,setSizes] = useState<Record<string,Proportions>>({human:defaults,...bases});
  const proportions=sizes[subject];
  const resetSize=human ? defaults : orc ? bases.orc : bases.goblin;
  const setProportions=(p:Proportions)=>setSizes(prev=>({...prev,[subject]:p}));
  const [panel,setPanel]=useState('build');
  const sizing=panel==='size';
  const detail=panel==='face' && subject==='goblin';
  const values = human ? maleBuild : orc ? orcBuild : goblinBuild;
  const setValues = human ? setMaleBuild : orc ? setOrcBuild : setGoblinBuild;
  const [original, setOriginal] = useState(false);
  const [targets, setTargets] = useState<string[] | null>(null);
  const [mode, setMode] = useState('manual');
  const [amount, setAmount] = useState(100);
  const [face, setFace] = useState(neutral);
  const [pose, setPose] = useState<Pose>('rest');
  const parts = useBuilderKit(face.ogre);
  const file = useFaceFile(face, original, parts.kit,sizes.goblin);
  const test = detail && !original ? pose : 'rest';
  const expression = useExpression(test);
  const ready = targets !== null && !parts.invalid && !file.pending && !original;
  const manual = mode === 'manual';
  const options = ['manual', ...['ref_young', 'ref_muscular'].filter(k => targets?.includes(k))]
    .map(value => ({ value, label: t('web.body_' + value) }));
  const { lean, full, muscle } = values;
  const build = original ? base : { lean: lean / 100, full: full / 100, muscle: muscle / 100 };
  const weights = human ? humanWeights(build) : build;
  const level = original ? 0 : face.ogre/100;
  const morphs = {
    jawOpen: level*.58,
    mouthUpperUpLeft: level*.34, mouthUpperUpRight: level*.34,
    eyeSquintLeft: level*.68, eyeSquintRight: level*.68,
    browDownLeft: level*.52, browDownRight: level*.52,
    ...(manual && !orc && !human ? build : base),
    ref_young: !original && mode === 'ref_young' ? amount / 100 : 0,
    ref_muscular: !original && mode === 'ref_muscular' ? amount / 100 : 0,
  };
  const download = url + '?download=true' + (manual
    ? '&lean=' + lean + '&full=' + full + '&muscle=' + muscle
    : '&reference=' + mode + '&amount=' + amount);

  //#GPT: switch the body and rig together, leaving the face and playing clip intact.
  function chooseReach(key:ReachKey) {
    const {lean,full,muscle,...size}=reachPresets[key];
    setOriginal(false);
    setMode('manual');
    setGoblinBuild({lean,full,muscle});
    setProportions(size);
  }

  function change(key: keyof typeof base, value: number) {
    setOriginal(false);
    setValues(prev => ({
      ...prev, ...(key === 'lean' ? { full: 0 } : key === 'full' ? { lean: 0 } : {}), [key]: value,
    }));
  }

  if(fitting) return <AutoFit motionUrl={clipUrl(workDir,'goblin')} reference={async k=>{
    const location=k==='goblin'?url:fileUrl(workDir+'/body_morph/'+(k==='orc'?'orc/evolved.glb':'human/male.glb'));
    const result=await fetch(location);
    if(!result.ok) throw Error('format');
    return result.arrayBuffer();
  }} close={()=>setFitting(false)} label={t('web.body_'+subject)}
    current={()=>animatedBody(workDir,orc||human?weights:morphs,proportions,
      orc?async()=>orcAsset!.bytes:human?undefined:file.source)} />;
  return <div className="work" style={{ gridTemplateColumns: 'minmax(0, 1fr) clamp(260px, 26vw, 350px)' }}>
    <div style={{ position: 'relative', minHeight: 0 }}>
      {transition && <Viewer3D url={clip} morphs={{evolution:progress}}
        onMeasured={m => setFitReady(!!m?.targets?.includes('evolution'))} />}
      {(orc || human) && asset && <div key={subject} style={{position:'absolute', inset:0}}>
        <Viewer3D url={asset.url} motion={motion} morphs={weights}
          proportions={original ? resetSize : proportions} onMeasured={m => setBuildReady(!!m?.targets?.includes(human?'strong':'lean'))} />
      </div>}
      <div style={{position:'absolute', inset:0, visibility:subject!=='goblin'?'hidden':'visible'}}>
      <Viewer3D url={file.url} proportions={original && subject==='goblin' ? bases.goblin : sizes.goblin}
        motion={subject==='goblin' && !detail ? motion : null} portrait={{face:original ? neutral : face, kit:original ? undefined : parts.kit}} closeup={detail} gaze={test === 'lookLeft' ? -1 : test === 'lookRight' ? 1 : 0}
        morphs={{ ...morphs, ...expression, jawOpen: test === 'open' || test === 'talk' ? expression.jawOpen : morphs.jawOpen,
          eyeSquintLeft:morphs.eyeSquintLeft*(1-expression.eyeBlinkLeft),
          eyeSquintRight:morphs.eyeSquintRight*(1-expression.eyeBlinkRight) }} onMeasured={m => setTargets(m ? m.targets ?? [] : null)} />
      </div>
      {subject==='goblin' && parts.invalid && <Text size="xs" role="status" c="red" style={{position:'absolute', left:10, right:10,
        bottom:48, padding:10, borderRadius:5, background:'var(--panel)', zIndex:3}}>{t('web.kit_invalid')}</Text>}
    </div>
    <div style={{ minHeight: 0, overflowY: 'auto', background: 'var(--panel)' }}>
    <Stack p="sm" gap="sm">
      <div>
        <Title order={4}>{t('web.body_title')}</Title>
        <Text size="xs" c="dimmed">{human ? 'male.glb' : transition ? 'evolution.glb' : orc ? 'evolved.glb' : 'archer_wiry_1'}</Text>
      </div>
      <SegmentedControl fullWidth size="xs" value={subject} data={[
        {value:'goblin', label:t('web.body_goblin')}, {value:'clip',label:t('web.evolve'),disabled:!orcAsset},
        {value:'orc', label:t('web.body_orc'),disabled:!orcAsset}, {value:'human',label:t('web.body_human')}
      ]} onChange={v => { setFitReady(false); setBuildReady(false); setMotion(null); setSubject(v); setPanel('build'); setOriginal(false); setPose('rest'); }} />
      {!transition && <Button variant="light" size="xs" onClick={()=>setFitting(true)}>{t('web.mfit_open')}</Button>}
      {human && failed && <Text c="red" role="alert">{t('web.human_error')}</Text>}
      {transition ? <Evolution url={clip} ready={fitReady} change={setProgress} /> : <>
      <SegmentedControl fullWidth size="xs" value={panel} onChange={v=>{setPanel(v);setPose('rest');}} data={[
        {value:'build',label:t(human || orc?'web.body_mode':'web.faceLab_body')},
        {value:'size',label:t('web.prop_tab')},
        ...(human || orc ? [] : [{value:'face',label:t('web.faceLab_face')}])
      ]} />
      {orc && !sizing && <Text size="xs" c="dimmed">{t('web.body_orc_hint')}</Text>}
      {!detail && (orc || human ? buildReady : !!targets) &&
        <OrcMotion key={subject} species={proportions.species} workDir={workDir} change={setMotion} />}
      {human && !sizing && <HumanPresets values={values} choose={p=>{ setOriginal(false); setMaleBuild(p); }} />}
      {sizing ? <HumanProportions value={proportions} choose={subject==='goblin'?chooseReach:undefined} change={p=>{ setOriginal(false); setProportions(p); }} />
        : !human && !orc && detail ? <FaceControls parts={parts} face={face} pose={test} change={f => { setOriginal(false); setFace(f); }}
        test={p => { setOriginal(false); setPose(p); }} /> : <>
      {!human && !orc && options.length > 1 && <Select label={t('web.body_mode')} data={options} value={mode}
        allowDeselect={false} onChange={v => { if (v) { setOriginal(false); setMode(v); setAmount(100); } }} />}
      {human || orc || manual ? <> {(['lean', 'full', 'muscle'] as const).map(key => {
        const label = t('web.body_' + key);
        return <div key={key}>
          <Group justify="space-between" mb="xs">
            <Text size="sm">{label}</Text>
            <Text size="sm" ff="monospace">{values[key]}%</Text>
          </Group>
          <Slider thumbLabel={label} value={values[key]} onChange={v => change(key, v)} label={null} />
        </div>;
      })}
      <Text size="xs" c="dimmed">{t('web.body_opposite')}</Text>
      </> : <>
        <div>
          <Group justify="space-between" mb="xs">
            <Text size="sm">{t('web.body_strength')}</Text>
            <Text size="sm" ff="monospace">{amount}%</Text>
          </Group>
          <Slider thumbLabel={t('web.body_strength')} value={amount} label={null}
            onChange={v => { setOriginal(false); setAmount(v); }} />
        </div>
        <Text size="xs" c="dimmed">{t('web.body_reference')}</Text>
      </>}
      </>}
      {!human && !orc && file.failed && <Text c="red">{t('web.faceLab_error')}</Text>}
      <Checkbox label={t('web.body_compare')} checked={original} onChange={e => setOriginal(e.currentTarget.checked)} />
      <Group grow wrap="nowrap"><Button variant="default" onClick={() => { setOriginal(false); setProportions(resetSize); if (orc || human) { setValues(base); return; } setFace(neutral); parts.reset(); setPose('rest'); setValues(base); setMode('manual'); setAmount(100); }}>{t('web.body_reset')}</Button>
      {orc || human ? <Button disabled={!buildReady || original} onClick={() => asset?.save(weights,proportions)}>{t('web.body_save')}</Button> : file.save ? <Button loading={file.pending} disabled={!ready} onClick={() => file.save?.(morphs)}>{t('web.body_save')}</Button>
        : <Button component="a" download href={ready ? download : undefined} disabled={!ready}>{t('web.body_save')}</Button>}
      </Group>
      {!detail && <Button variant="light" disabled={orc || human ? !buildReady || original : !ready} loading={motionSave.loading}
        onClick={()=>motionSave.save(orc || human ? weights : morphs,proportions,
          orc ? async()=>orcAsset!.bytes : human ? undefined : file.source)}>{t('web.human_animated')}</Button>}
      <GodotExport disabled={orc || human ? !buildReady || original : !ready}
        workDir={workDir} exportDir={exportDir} size={proportions} build={values} morphs={morphs}
        portrait={{face,kit:parts.kit,params:parts.params}}
        source={orc ? async()=>orcAsset!.bytes : file.source} />
      {motionSave.failed && <Text c="red" role="alert">{t('web.human_motion_error')}</Text>}
      {!human && !orc && !detail && <Text size="xs" c="dimmed">{t('web.body_hint')}</Text>}
      </>}
    </Stack>
    </div>
  </div>;
}

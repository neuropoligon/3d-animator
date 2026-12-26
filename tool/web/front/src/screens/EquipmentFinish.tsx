import { useEffect, useState } from 'react';
import { Alert, Button, Checkbox, FileButton, Group, Modal, Progress, SegmentedControl, Select, Stack, Text, UnstyledButton } from '@mantine/core';
import { IconDeviceFloppy, IconDownload, IconFolderOpen, IconWand } from '@tabler/icons-react';
import { useSessionStorage } from '@mantine/hooks';
import { fileUrl, live, post, upload, useStore } from '../api';
import { useT } from '../i18n';
import Viewer3D from '../components/Viewer3D';
import ModelThumb, { freshThumb } from '../components/ModelThumb';
import { pickModel } from '../components/ModelPicker';
import { zoom } from '../components/Zoom';
import FinishChat from './FinishChat';
import type { MadeRow } from './EquipSteps';

//#GPT: allow UV work on paired items without enabling mirroring.
const centered = ['cuirass', 'helmet', 'belt', 'skirt', 'groin_guard'];
const kinds = [...centered, 'boot', 'bracer', 'glove', 'cuisse', 'greave', 'pauldron', 'poleyn', 'other'];
export type Result = {
  folder: string; id: string; before: number; after: number; mirrored: boolean; guarded: boolean;
  details: boolean; caps: number; pits: number; lines: number; arcs: number;
  correction?: { before: number; after: number; restored: number };
  fitStatus?: string; fit?: { before: number; after: number; maxMm: number };
  motionStatus?: string;
  motion?: { clips: number; poses: number; flagged: number;
    worst?: { clip: string; seconds: number; frame: number; bone: string } };
  seams?: { edges: number; lines: number; arcs: number; slopes: number } | null;
  bodyMask?: string; maskStats?: { restored: number; added: number };
  rigged?: boolean; tailored?: boolean; islands?: number; warning?: string;
  assistant?: boolean;   // (built by the assistant, FinishChat)
};
type State = {
  path?: string; kind: string; symmetry: boolean; materials: boolean; details: boolean; seams?: boolean; tailor: boolean; motion?: boolean; fitMotion?: boolean;
  job?: {id: string; token: string; paint: boolean; chat?: boolean}; ai?: boolean; chat?: string; result?: Result; painted?: Result; view: string; style?: string;
  sample?: string;   // (the artist's proposal shown large, FinishChat)
  saved?: Record<string, string>;   // (a version's id -> the file it was saved to)
};
const initial: State = { kind: 'other', symmetry: true, materials: true, details: true, tailor: false, view: 'before' };
const leaf = (p: string) => p.split(/[\\/]/).pop() || '';

//#GPT: keep the draft per character while the equipment editor and shared task queue remain mounted.
export default function EquipmentFinish({ rows, scope, onReplaced }: { rows: MadeRow[]; scope: string; onReplaced?: () => void }) {
  const t = useT();
  const tr = (key: string, ...args: unknown[]) => t('finish.' + key, ...args);
  const [s, set] = useSessionStorage<State>({ key: 'sf3d.finish.' + scope, defaultValue: initial, getInitialValueInEffect: false });
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const style = s.style ?? 'steel';
  const task = useStore(live, x => s.job ? x.tasks[s.job.id] : undefined);
  const connected = useStore(live, x => x.connected);
  const busy = sending || !!s.job;
  const r = s.result;
  const out = s.painted && s.view !== 'base' ? s.painted : r;
  const file = (name: string) => fileUrl(out!.folder + '/' + name);
  // (the run keeps the model as it was: the file itself may have been replaced by the improved one)
  const source = r ? fileUrl(r.folder + '/source.glb') : s.path && fileUrl(s.path);
  const worn = rows.some(row => row.glb === s.path);
  const savedTo = out && s.saved?.[out.id];
  const [asking, setAsking] = useState(false);
  const [saving, setSaving] = useState(false);
  const preview = !r || s.view === 'before' ? source : file('result.glb');
  const update = (patch: Partial<State>) => set(prev => ({ ...prev, ...patch }));

  useEffect(() => {
    if (!s.job || !connected) return;
    if (!task || task.meta.finish !== s.job.token) {
      const timer = setTimeout(() => { setError(t('finish.failed')); set(prev => ({ ...prev, job: undefined })); }, 6000);
      return () => clearTimeout(timer);
    }
    if (task.status === 'done') {
      set(prev => ({ ...prev, job: undefined, view: 'after', ...(prev.job?.paint
        ? { painted: task.result } : prev.job?.chat ? task.result?.sample ? { sample: task.result.sample, view: 'sample' } : task.result?.result ? { result: task.result.result, painted: undefined } : { view: prev.view }
        : { result: task.result, painted: undefined }) }));
    } else if (['error', 'cancelled'].includes(task.status)) {
      if (task.status === 'error' && !s.job.chat) setError(task.error?.replace(/^RuntimeError: /, '') || t('finish.failed'));
      set(prev => ({ ...prev, job: undefined }));
    }
  }, [s.job, task, connected, set, t]);

  //#GPT: reset previous outputs when selecting a different item.
  const choose = (path: string) => {
    const stem = leaf(path).toLowerCase().replace(/\.glb$/, '');
    const kind = kinds.find(k => stem === k || stem.startsWith(k + '_')) || 'other';
    setError(''); set(prev => ({ ...initial, path, kind, ai: prev.ai }));
    // the shown version is saved in its own folder: the app's working copy is not needed any more
    if (out && savedTo) post('/api/equip/finish/drop', { id: out.id }).catch(() => {});
  };
  // the improved piece into the folder its model came from: beside it, or in its place (the old one to the Recycle Bin)
  const save = async (how: 'beside' | 'replace') => {
    if (!out || !s.path) return;
    setAsking(false); setSaving(true); setError('');
    try {
      const { path } = await post<{path: string}>('/api/equip/finish/save', { id: out.id, how, path: s.path });
      set(prev => ({ ...prev, saved: { ...prev.saved, [out.id]: path } }));
      if (how === 'replace') { freshThumb(s.path); onReplaced?.(); }
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg.startsWith('finish.') ? t(msg) : msg);
    } finally { setSaving(false); }
  };
  //#GPT: pair the task number with the unique run token across server restarts.
  const submit = async (op: string, image?: File) => {
    setSending(true); setError('');
    try {
      const atlas = image ? (await upload([image]))[0].path : undefined;
      const job = await post<{id: string; token: string}>('/api/equip/finish', {
        op, path: s.path, kind: s.kind, symmetry: s.symmetry, materials: s.materials, details: s.details,
        seams: s.seams !== false, tailor: s.tailor, motion: s.motion !== false, fitMotion: s.fitMotion !== false, id: r?.id, style, atlas,
      });
      update({ job: { ...job, paint: op !== 'improve' } });
    } catch (e) {
      const msg = (e as Error).message;
      setError(msg.startsWith('finish.') ? t(msg) : msg);
    } finally { setSending(false); }
  };
  // the model is chosen as in «Fit and import» (the user, 2026-12-25): our window with folders, pictures and a 3D
  // preview, taken by its path; the character's own pieces are pictures below
  const pick = async () => {
    const p = await pickModel({ key: 'finish', title: tr('pick') });
    if (p) choose(p.path);
  };
  const views = ['before', ...(s.sample ? ['sample'] : []), ...(s.painted ? ['base'] : []), ...(r ? ['after', 'uv'] : [])];
  const view = views.includes(s.view) ? s.view : 'before';
  return <div className="work" style={{ gridTemplateColumns: 'minmax(0, 1fr) clamp(295px, 26vw, 370px)' }}>
    <div style={{ position: 'relative', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {(r || s.sample) && <Group justify="center" py={6}>
        <SegmentedControl size="xs" value={view} onChange={view => update({ view })}
          data={views.map(value => ({ value, label: tr(value === 'after' && s.painted ? 'painted' : value) }))} />
      </Group>}
      <div style={{ position: 'relative', flex: 1, minHeight: 0 }}>
        <Viewer3D key={s.path} url={preview || null} empty={tr('empty')} closeup={false} />
        {view === 'sample' && <div style={{ position: 'absolute', inset: 0, background: 'var(--panel)', zIndex: 5 }}>
          <img alt={tr('sample')} src={fileUrl(s.sample!)} className="zoomable" onClick={() => zoom([s.sample!])} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        </div>}
        {r && s.view === 'uv' && <div style={{ position: 'absolute', inset: 0, background: 'var(--panel)', zIndex: 5 }}>
          <img alt={tr('uv')} src={file('color.png')} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        </div>}
      </div>
    </div>
    <div className="panel" style={{ overflowY: 'auto' }}>
      <Stack gap="sm" p="md">
        <Text fw={700}>{tr('title')}</Text>
        <Button variant="light" disabled={busy} leftSection={<IconFolderOpen size={16}/>} onClick={pick}>{tr('upload')}</Button>
        {rows.length > 0 && !(s.path && s.ai) && <Stack gap={4}>
          <Text size="xs" c="dimmed">{tr('saved')}</Text>
          <div className="finish-tiles">
            {rows.map(x => <UnstyledButton key={x.glb} disabled={busy} title={x.item + ' · ' + x.label}
              className={'mpick-tile' + (x.glb === s.path ? ' on' : '')} onClick={() => x.glb !== s.path && choose(x.glb)}>
              <ModelThumb path={x.glb} size={72} />
              <Text size="xs" truncate>{x.item}</Text>
            </UnstyledButton>)}
          </div>
        </Stack>}
        {s.path ? <Group gap={10} wrap="nowrap">
          <ModelThumb path={s.path} size={56} zoom />
          <Text size="sm" fw={600} style={{ minWidth: 0, overflowWrap: 'anywhere' }} title={s.path}>{leaf(s.path)}</Text>
        </Group> : <Text size="xs" c="dimmed">{tr('inputHelp')}</Text>}
        {error && <Alert color="red" onClose={() => setError('')} withCloseButton>{error}</Alert>}
        {s.path && <SegmentedControl size="xs" value={s.ai ? 'ai' : 'tools'} onChange={v => update({ ai: v === 'ai' })}
          data={[{ value: 'tools', label: tr('tabTools') }, { value: 'ai', label: tr('tabAi') }]} />}
        {s.path && s.ai && <FinishChat key={s.path} path={s.path} kind={s.kind} chat={s.chat} busy={busy} task={task} tr={tr}
          run={r && !r.assistant && s.view !== 'before' ? out!.id : undefined}
          onJob={(job, chat) => update({ job: { ...job, paint: false, chat: true }, chat })}
          onShow={result => update({ result, painted: undefined, view: 'after' })}
          onSample={sample => update({ sample, view: 'sample' })}
          onCancel={() => s.job && post('/api/tasks/' + s.job.id + '/cancel').catch(e => setError(String(e)))}
          onReset={() => update({ chat: undefined, sample: undefined, view: view === 'sample' ? 'before' : s.view })} />}
        {s.path && !s.ai && <>
          <Select label={tr('kind')} allowDeselect={false} disabled={busy} value={s.kind}
            data={kinds.map(value => ({ value, label: tr(value) }))} onChange={kind => kind && update({kind})} />
          {centered.includes(s.kind) && <Checkbox label={tr('symmetry')} description={tr('symHelp')} checked={s.symmetry} disabled={busy}
            onChange={e => update({ symmetry: e.currentTarget.checked })} />}
          <Checkbox label={tr('details')} description={tr('detailsHelp')} disabled={busy} checked={s.details}
            onChange={e => update({ details: e.currentTarget.checked })}/>
          <Checkbox label={tr('seams')} description={tr('seamsHelp')} disabled={busy} checked={s.seams !== false}
            onChange={e => update({ seams: e.currentTarget.checked })}/>
          <Checkbox label={tr('materials')} disabled={busy} checked={s.materials}
            onChange={e => update({ materials: e.currentTarget.checked })}/>
          <Checkbox label={tr('tailor')} description={tr('tailorHelp')} disabled={busy}
            checked={s.tailor} onChange={e => update({ tailor: e.currentTarget.checked })} />
          {rows.some(row => row.glb === s.path) && <Checkbox label={tr('motion')} description={tr('motionHelp')}
            disabled={busy} checked={s.motion !== false} onChange={e => update({ motion: e.currentTarget.checked })} />}
          {rows.some(row => row.glb === s.path) && s.motion !== false && <Checkbox label={tr('fitMotion')}
            description={tr('fitHelp')} disabled={busy} checked={s.fitMotion !== false}
            onChange={e => update({ fitMotion: e.currentTarget.checked })} />}
          {!busy && <Button onClick={() => submit('improve')} leftSection={<IconWand size={16}/>}>{tr('run')}</Button>}
          {busy && <><Progress animated value={(task?.progress || .01) * 100}/>
            <Group justify="space-between"><Text size="sm">{tr('busy')} {Math.round((task?.progress || 0)*100)}%</Text>
              {s.job && task?.meta.finish === s.job.token && <Button variant="subtle" size="compact-xs"
                onClick={() => post('/api/tasks/' + s.job!.id + '/cancel').catch(e => setError(String(e)))}>{tr('cancel')}</Button>}</Group></>}
        </>}
        {r && out && <>
          <Text size="sm" fw={700}>{tr('triangles')} {r.before.toLocaleString()} → {r.after.toLocaleString()}</Text>
          {!r.assistant && <>
            <Text size="xs">{tr(r.guarded ? 'guard' : r.mirrored ? 'mirrorOk' : 'noMirror')}</Text>
            <Text size="xs">{tr('features',r.lines,r.arcs)}{r.details && <><br/>{tr('small',r.caps,r.pits)}</>}</Text>
          </>}
          {r.assistant && worn && <Text size="xs" c="dimmed">{tr('aiNoMotion')}</Text>}
          {r.seams && <Text size="xs" c="teal">{tr('seamsDone',r.seams.edges,r.seams.lines,r.seams.arcs,r.seams.slopes)}</Text>}
          {r.rigged && r.tailored && <Text size="xs">{tr('rigged')}</Text>}
          {/* //#GPT: keep the download stem identical to its GLB for Godot. */}
          {out.bodyMask === 'maskReady' && out.maskStats ? <>
            <Text size="xs">{tr('maskReady',out.maskStats.restored,out.maskStats.added)}</Text>
            <Button component="a" variant="light" size="xs" download={leaf(s.path!).replace(/\.glb$/i,'_improved.mask.json')}
              href={file('result.mask.json')}>{tr('downloadMask')}</Button>
          </> : out.bodyMask && <Alert color="yellow">{tr(out.bodyMask)}</Alert>}
          {/* //#GPT: distinguish accepted changes from unresolved motion warnings. */}
          {out.motionStatus === 'motionReady' && out.motion ? <>
            {out.correction && (out.correction.restored > 0
              ? <Text size="xs" c="teal">{tr('motionRepair',out.correction.restored,out.correction.before,out.correction.after)}</Text>
              : out.correction.before > 0 && <Text size="xs" c="dimmed">{tr('motionKeep')}</Text>)}
            <Text size="xs">{tr('motionStats',out.motion.clips,out.motion.poses,out.motion.flagged)}</Text>
            {out.motion.worst && <Alert color="yellow">{tr('motionWorst',out.motion.worst.clip,
              out.motion.worst.frame,out.motion.worst.seconds.toFixed(2),out.motion.worst.bone)}</Alert>}
            <Button component="a" variant="subtle" size="xs" download="motion.json"
              href={file('motion.json')}>{tr('motionReport')}</Button>
          </> : out.motionStatus && <Text size="xs" c="dimmed">{tr(out.motionStatus)}</Text>}
          {/* //#GPT: geometry counts refer to the same mask on both sides of the comparison. */}
          {out.fitStatus === 'fitReady' && out.fit
            ? <Text size="xs" c="teal">{tr('fitReady',out.fit.before,out.fit.after,out.fit.maxMm.toFixed(2))}</Text>
            : out.fitStatus && <Text size="xs" c="dimmed">{tr(out.fitStatus)}</Text>}
          {r.warning && <Alert color="yellow">{tr(r.warning)}</Alert>}
          {savedTo && <Alert color="teal" p="xs">
            <Text size="xs" style={{ overflowWrap: 'anywhere' }}>{tr('savedTo', savedTo)}</Text>
            <Text size="xs" c="dimmed">{tr('savedDrop')}</Text>
          </Alert>}
          {!worn && <Button disabled={busy} loading={saving} leftSection={<IconDeviceFloppy size={16}/>} onClick={() => save('beside')}>{tr('save')}</Button>}
          <Button disabled={busy} loading={saving} variant={worn ? 'filled' : 'light'} onClick={() => setAsking(true)}>{tr(worn ? 'replaceWorn' : 'replace')}</Button>
          <Text size="xs" c="dimmed">{worn ? tr('wornNote') : tr('saveHelp', leaf(s.path!).replace(/(_improved(_\d+)?)?\.glb$/i, '_improved.glb'))}</Text>
          <Modal opened={asking} onClose={() => setAsking(false)} centered title={<Text fw={700}>{tr('replaceAsk', leaf(s.path!))}</Text>}>
            <Stack gap="sm">
              <Text size="sm">{tr('replaceHelp')}</Text>
              {worn && <Text size="sm">{tr('wornHelp')}</Text>}
              <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>{s.path}</Text>
              <Group justify="flex-end">
                <Button variant="default" onClick={() => setAsking(false)}>{tr('cancel')}</Button>
                <Button onClick={() => save('replace')}>{tr(worn ? 'replaceWorn' : 'replace')}</Button>
              </Group>
            </Stack>
          </Modal>
          <Group grow>
            <Button component="a" variant="default" size="xs" download={leaf(s.path!).replace(/\.glb$/i,'_improved.glb')} href={file('result.glb')} leftSection={<IconDownload size={15}/>}>{tr('download')}</Button>
            <Button component="a" variant="default" size="xs" download="armor.zip" href={file('armor.zip')}>{tr('zip')}</Button>
          </Group>
          <Button variant="subtle" size="xs" leftSection={<IconFolderOpen size={16}/>} onClick={() => post('/api/open',{path: savedTo ? s.path : out.folder}).catch(e => setError(String(e)))}>{tr('open')}</Button>
          {r.tailored ? <>
            <Text size="sm" fw={600}>{tr('paint')} · {tr('islands',r.islands)}</Text>
            <Button component="a" variant="subtle" download="color.png" href={file('color.png')}>{tr('color')}</Button>
            <SegmentedControl size="xs" value={style} onChange={value => update({style: value})} disabled={busy}
              data={['steel','mixed'].map(value => ({ value, label: tr(value) }))}/>
            <FileButton accept=".png" onChange={f => { if (f) submit('paint',f); }}>
              {props => <Button {...props} disabled={busy} variant="default">{tr('loadPng')}</Button>}
            </FileButton>
            <Text size="xs" c="dimmed">{tr('send')}</Text>
            <Button disabled={busy} variant="light" onClick={() => submit('generate')}>{tr('generate')}</Button>
          </> : <Text size="xs" c="dimmed">{tr('repaintHelp')}</Text>}
        </>}
      </Stack>
    </div>
  </div>;
}

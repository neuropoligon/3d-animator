import { useCallback, useEffect, useRef, useState } from 'react';
import { ActionIcon, Alert, Button, CloseButton, FileButton, Group, Loader, Modal, NumberInput, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconArrowBackUp, IconPhotoPlus, IconSend } from '@tabler/icons-react';
import { useLocalStorage } from '@mantine/hooks';
import { get, post, upload, type TaskSummary } from '../api';
import { ZoomImage } from '../components/Zoom';
import type { Result } from './EquipmentFinish';
import { SampleCard, SampleOrder, type OrImage, type Order } from './FinishSample';

type Message = { who: 'you' | 'ai' | 'app'; text: string; time: string; pics?: string[]; parts?: number; triangles?: number; version?: number; error?: boolean;
  proposal?: number; sheet?: string; views?: string[]; missing?: string[] };
type Talk = { id: string; folder: string; messages: Message[]; cost?: number; stage?: string; versions: { n: number; triangles: number; result: Result | null }[] };
type Ways = { claude: boolean; codex: boolean; openrouter: boolean; openrouter_model: string; openrouter_image_model?: string; signed_out?: string[] };
type Engine = 'claude' | 'codex' | 'openrouter';
type Setup = { engine?: Engine; model?: string; passes: number };
type OrModel = { id: string; name: string };
const names = { claude: 'Claude', codex: 'Codex', openrouter: 'OpenRouter' };

// The assistant of «Improve equipment»: words and pictures in, versions of the piece out (tool/web/finish_chat.py).
export default function FinishChat({ path, kind, chat, run, busy, task, tr, onJob, onShow, onSample, onCancel, onReset }: {
  path: string; kind: string; chat?: string; run?: string; busy: boolean; task?: TaskSummary;
  tr: (key: string, ...args: unknown[]) => string;
  onJob: (job: { id: string; token: string }, chat: string) => void; onShow: (r: Result) => void; onSample: (picture: string) => void; onCancel: () => void; onReset: () => void;
}) {
  const [talk, setTalk] = useState<Talk>();
  const [ways, setWays] = useState<Ways>();
  const [models, setModels] = useState<OrModel[]>([]);
  const [painters, setPainters] = useState<OrImage[]>([]);
  const [setup, setSetup] = useLocalStorage<Setup>({ key: 'sf3d.finish.ai', defaultValue: { passes: 3 }, getInitialValueInEffect: false });
  // until the user picks one: the first program that is signed in (OpenRouter is paid, never by itself)
  const engine = setup.engine || (['claude', 'codex'] as const).find(e => ways?.[e] && !ways.signed_out?.includes(e)) || 'claude';
  const [text, setText] = useState('');
  const [files, setFiles] = useState<{ file: File; url: string }[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [asking, setAsking] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const said = useCallback((e: unknown) => { const m = (e as Error).message; setError(m.startsWith('finish.') ? tr(m.slice(7)) : m); }, [tr]);

  const catalogue = () => {
    get<{ text: OrModel[]; image: OrImage[] }>('/api/settings/openrouter_models').then(r => { setModels(r.text); setPainters(r.image); }).catch(() => {});
  };
  useEffect(() => { get<Ways>('/api/equip/finish/engines').then(setWays).catch(() => {}); }, []);
  useEffect(() => {
    if (engine === 'openrouter' && ways?.openrouter && !models.length)
      catalogue();
  }, [engine, ways, models.length]);   // eslint-disable-line react-hooks/exhaustive-deps
  // the talk is on the server: read again while it works, and once it has ended
  useEffect(() => {
    if (!chat) { setTalk(undefined); return; }
    let off = false;
    const read = () => get<Talk>('/api/equip/finish/chat/' + chat).then(r => { if (!off) setTalk(r); }).catch(() => { if (!off && !busy) onReset(); });
    read();
    const timer = busy ? setInterval(read, 2500) : undefined;
    return () => { off = true; clearInterval(timer); };
  }, [chat, busy]);   // eslint-disable-line react-hooks/exhaustive-deps
  const count = talk?.messages.length || 0;
  useEffect(() => {
    const box = list.current, down = () => box?.scrollTo({ top: 1e6 });
    down();
    box?.addEventListener('load', down, true);   // (a new message's pictures come after it and push it out of sight)
    const timer = setTimeout(() => box?.removeEventListener('load', down, true), 4000);
    return () => { clearTimeout(timer); box?.removeEventListener('load', down, true); };
  }, [count, busy]);

  const add = (more: File[]) => setFiles(old => [...old, ...more.filter(f => /^image\/(png|jpeg|webp)$/.test(f.type)).map(file => ({ file, url: URL.createObjectURL(file) }))].slice(0, 6));
  const drop = (i: number) => setFiles(old => { URL.revokeObjectURL(old[i].url); return old.filter((_, k) => k !== i); });
  // what: nothing = the message as it is; draw = a reference first; accept = the correction by a reference the user has looked at
  const ask = async (what: { draw?: true; again?: number; accept?: number } & Partial<Order>, words = text, own = true) => {
    if (busy || sending) return;
    setSending(true); setError('');
    try {
      const images = own && files.length ? (await upload(files.map(f => f.file))).map(f => f.path) : [];
      const r = await post<{ id: string; token: string; chat: string }>('/api/equip/finish/chat', {
        chat: talk?.id, path, run, kind, text: words, images, engine, passes: setup.passes,
        model: engine === 'openrouter' ? setup.model || ways?.openrouter_model : undefined, ...what,
      });
      if (own) { files.forEach(f => URL.revokeObjectURL(f.url)); setText(''); setFiles([]); }
      onJob({ id: r.id, token: r.token }, r.chat);
    } catch (e) { said(e); } finally { setSending(false); }
  };
  const send = () => { if (text.trim() || files.length) ask({}); };
  const back = async (version: number) => {
    setError('');
    try {
      const r = await post<{ id: string; token: string; chat: string }>(`/api/equip/finish/chat/${talk!.id}/back`, { version });
      onJob({ id: r.id, token: r.token }, r.chat);
    } catch (e) { said(e); }
  };
  const last = talk?.versions.length || 0;
  const drawn = [...(talk?.messages || [])].reverse().find(m => m.proposal), sample = drawn?.proposal || 0;
  // the step the user is at: nothing drawn yet, or a drawing no version was made after
  const waits = !last || !!drawn && talk!.messages.indexOf(drawn) > talk!.versions.length && !talk!.messages.slice(talk!.messages.indexOf(drawn)).some(m => m.version);

  return <Stack gap="sm">
    <div className="fchat" ref={list}>
      {!talk && <Text size="sm" c="dimmed">{tr('aiHello')}</Text>}
      {!talk && run && <Text size="xs" c="dimmed">{tr('aiFrom')}</Text>}
      {talk?.messages.map((m, i) => {
        const v = m.version ? talk.versions[m.version - 1] : undefined;
        return <div key={i} className={'fchat-row ' + m.who + (m.error ? ' bad' : '')}>
          {m.text && <Text size="sm" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{m.text}</Text>}
          {!!m.proposal && <SampleCard tr={tr} folder={talk.folder} pic={m.pics![0]} sheet={m.sheet} views={m.views || []} missing={m.missing || []}
            last={m.proposal === sample} busy={busy || sending} onShow={() => onSample(talk.folder + '/' + m.pics![0])}
            onAccept={() => ask({ accept: m.proposal }, '', false)} />}
          {!m.proposal && !!m.pics?.length && <div className="fchat-pics">
            {m.pics.map(p => <ZoomImage key={p} src={talk.folder + '/' + p} group={m.pics!.map(q => talk.folder + '/' + q)} />)}
          </div>}
          {m.parts !== undefined && !v && <Text size="xs" c="dimmed">{tr('aiParts', m.parts, m.triangles!.toLocaleString())}</Text>}
          {v && <Group gap={6} mt={4}>
            <Text size="xs" fw={600}>{tr('aiVersion', v.n, v.triangles.toLocaleString())}</Text>
            {v.result && <Button size="compact-xs" variant="light" onClick={() => onShow(v.result!)}>{tr('aiShow')}</Button>}
            {v.result && v.n !== last && <Button size="compact-xs" variant="subtle" disabled={busy} leftSection={<IconArrowBackUp size={13} />} onClick={() => back(v.n)}>{tr('aiReturn')}</Button>}
          </Group>}
        </div>;
      })}
      {busy && <Group gap={8} wrap="nowrap"><Loader size={14} />
        <Text size="xs" c="dimmed" style={{ minWidth: 0 }}>{talk?.stage || tr('busy')} · {Math.round((task?.progress || 0) * 100)}%</Text>
        <Button variant="subtle" size="compact-xs" onClick={onCancel}>{tr('cancel')}</Button></Group>}
    </div>
    <SampleOrder tr={tr} busy={busy || sending} main={waits} sample={sample} fits={!!drawn?.views?.length} ways={ways} models={painters}
      onNeedModels={() => { if (!painters.length) catalogue(); }} onAccept={() => ask({ accept: sample }, '', false)}
      onDraw={(o, remark) => sample ? ask({ draw: true, again: sample, ...o }, remark, false) : ask({ draw: true, ...o })} />
    {error && <Alert color="red" onClose={() => setError('')} withCloseButton>{error}</Alert>}
    <div onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); add([...e.dataTransfer.files]); }}>
      {files.length > 0 && <div className="fchat-pics" style={{ marginBottom: 6 }}>
        {files.map((f, i) => <div key={f.url} style={{ position: 'relative' }}><img src={f.url} alt="" />
          <CloseButton size="xs" variant="filled" style={{ position: 'absolute', top: 2, right: 2 }} onClick={() => drop(i)} /></div>)}
      </div>}
      <Textarea autosize minRows={2} maxRows={8} value={text} placeholder={tr('aiPlaceholder')} disabled={busy} aria-label={tr('tabAi')}
        onChange={e => setText(e.currentTarget.value)}
        onPaste={e => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); add(f); } }}
        onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
      <Group mt={6} gap={6}>
        <FileButton accept="image/png,image/jpeg,image/webp" multiple onChange={f => add(f)}>
          {props => <ActionIcon {...props} variant="default" size={30} disabled={busy} title={tr('aiAttach')} aria-label={tr('aiAttach')}><IconPhotoPlus size={17} /></ActionIcon>}
        </FileButton>
        <Button style={{ flex: 1 }} size="xs" loading={sending} disabled={busy || !(text.trim() || files.length)} leftSection={<IconSend size={15} />} onClick={send}>{tr('aiSend')}</Button>
      </Group>
    </div>
    <Group grow align="flex-start" gap="xs">
      <Select size="xs" label={tr('aiEngine')} allowDeselect={false} disabled={busy} value={engine}
        data={(Object.keys(names) as Engine[]).map(value => ({ value, label: names[value] + (ways && !ways[value] ? ` (${tr('aiMissing')})` : ''), disabled: !!ways && !ways[value] }))}
        onChange={v => v && setSetup({ ...setup, engine: v as Engine })} />
      <NumberInput size="xs" label={tr('aiPasses')} min={1} max={6} clampBehavior="strict" disabled={busy} value={setup.passes} title={tr('aiPassesHelp')}
        onChange={v => typeof v === 'number' && setSetup({ ...setup, passes: v })} />
    </Group>
    {engine === 'openrouter' && <Select size="xs" searchable label={tr('aiModel')} allowDeselect={false} disabled={busy} value={setup.model || ways?.openrouter_model || null}
      data={(models.length ? models.map(m => m.id) : [setup.model || ways?.openrouter_model || '']).filter(Boolean)} limit={60}
      onChange={v => v && setSetup({ ...setup, model: v })} />}
    {ways && engine !== 'openrouter' && ways.signed_out?.includes(engine) && <Alert color="yellow" p="xs">
      <Text size="xs">{tr(engine + 'Login')}</Text>
    </Alert>}
    <Text size="xs" c="dimmed">{tr(engine === 'openrouter' ? 'aiPaid' : 'aiSub')}{talk?.cost ? ' ' + tr('aiCost', talk.cost.toFixed(2)) : ''}</Text>
    {talk && !busy && <Button size="compact-xs" variant="subtle" style={{ alignSelf: 'flex-start' }} onClick={() => setAsking(true)}>{tr('aiNew')}</Button>}
    <Modal opened={asking} onClose={() => setAsking(false)} centered title={<Text fw={700}>{tr('aiNew')}</Text>}>
      <Stack gap="sm"><Text size="sm">{tr('aiNewAsk')}</Text>
        <Group justify="flex-end"><Button variant="default" onClick={() => setAsking(false)}>{tr('cancel')}</Button>
          <Button onClick={() => { setAsking(false); onReset(); }}>{tr('aiNew')}</Button></Group></Stack>
    </Modal>
  </Stack>;
}

// Improve → «Draw a reference»: one button has the whole character redrawn clean by an AI (the app takes it from every
// side itself, the head apart), the drawing opens on the stage, and only the user's yes lays it on the model
// (tool/model_sample.py). A remark has it drawn again, the whole of it or one half.
import { useState } from 'react';
import { Button, Collapse, Group, Loader, SegmentedControl, Stack, Text, Textarea, TextInput, UnstyledButton } from '@mantine/core';
import { IconArrowBackUp, IconBrush, IconCheck, IconChevronDown, IconChevronRight } from '@tabler/icons-react';
import { useLocalStorage } from '@mantine/hooks';
import { useT } from '../i18n';
import { ZoomImage } from '../components/Zoom';

export interface SampleHalf { path: string; shots: string; views: string[]; missing: string[] }
export interface SampleItem { n: number; when: string; by: string; remark?: string; part?: string; body: SampleHalf; head?: SampleHalf }
export interface Samples { items: SampleItem[]; accepted?: number | null; can_drop: boolean; rigs: string[]; rigs_left: string[] }
export type SampleOrder = { brief?: string; remark?: string; part?: string };

type Props = {
  data: Samples; cur: SampleItem | undefined; onCur: (n: number) => void; busy: null | 'draw' | 'accept' | 'other'; rigged: boolean;
  ai: string; onAi: (v: string) => void; aiOk: boolean; aiModel?: string | null; label: (view: string) => string;
  onDraw: (o: SampleOrder) => void; onAccept: (n: number) => void; onDrop: () => void; onLook: () => void;
};

export function SamplePanel({ data, cur, onCur, busy, rigged, ai, onAi, aiOk, aiModel, label, onDraw, onAccept, onDrop, onLook }: Props) {
  const t = useT();
  const [brief, setBrief] = useLocalStorage<string>({ key: 'sf3d.imp_smp_brief', defaultValue: '', getInitialValueInEffect: false });
  const [open, setOpen] = useState(false);
  const [remark, setRemark] = useState('');
  const [part, setPart] = useState('all');
  const on = !!cur && data.accepted === cur.n;
  const fits = !!cur && cur.body.views.length > 0;
  const missing = cur ? [...cur.body.missing, ...(cur.head?.missing || [])] : [];
  const draw = (again: boolean) => {
    onDraw({ brief: brief || undefined, ...(again ? { remark: remark.trim(), part: cur?.head ? part : 'all' } : {}) });
    setRemark('');
  };
  return <Stack gap={8}>
    <div className="imp-head">{t('web.imp_smp')}</div>
    <div className="field-note">{t('web.imp_smp_note')}</div>
    {(busy === 'draw' || busy === 'accept') && <Group gap={8} role="status"><Loader size={14} /><Text size="sm">{t(busy === 'draw' ? 'web.imp_smp_busy_draw' : 'web.imp_smp_busy_accept')}</Text></Group>}

    {cur && <>
      {data.items.length > 1 && <SegmentedControl size="xs" value={String(cur.n)} onChange={(v) => { onCur(+v); onLook(); }}
        data={data.items.map((x) => ({ value: String(x.n), label: String(x.n) + (data.accepted === x.n ? ' ✓' : '') }))} />}
      <UnstyledButton onClick={onLook} aria-label={t('web.imp_smp_look')} className="smp-thumbs">
        {[cur.body, cur.head].map((h) => h && <img key={h.path} src={`/file=${h.path}`} alt="" />)}
      </UnstyledButton>
      {!fits ? <Text size="xs" c="yellow.5">{t('web.imp_smp_bad')}</Text>
        : missing.length > 0 && <Text size="xs" c="yellow.5">{t('web.imp_smp_missing', missing.map(label).join(', '))}</Text>}
      {fits && !cur.head && <Text size="xs" c="dimmed">{t('web.imp_smp_nohead')}</Text>}
      {on ? <Text size="sm">{t('web.imp_smp_on')}</Text> : fits && <>
        <Button leftSection={<IconCheck size={16} />} disabled={!!busy} onClick={() => onAccept(cur.n)}>{t('web.imp_smp_accept')}</Button>
        <Text size="xs" c="dimmed">{t('web.imp_smp_accept_note')}{rigged ? ' ' + t('web.imp_smp_rig_note') : ''}</Text></>}
      {on && data.rigs.length > 0 && <Text size="xs" c="dimmed">{t('web.imp_smp_rigs', data.rigs.join(', '))}</Text>}
      {on && data.rigs_left.length > 0 && <Text size="xs" c="yellow.5">{t('web.imp_smp_rigs_left', data.rigs_left.join(', '))}</Text>}
    </>}
    {data.can_drop && <Button variant="subtle" color="gray" size="compact-sm" style={{ alignSelf: 'flex-start' }} disabled={!!busy}
      leftSection={<IconArrowBackUp size={14} />} onClick={onDrop}>{t('web.imp_smp_drop')}</Button>}

    <SegmentedControl size="xs" fullWidth value={ai} onChange={onAi} disabled={!!busy} data={[
      { value: 'codex', label: t('web.imp_sides_codex') }, { value: 'openrouter', label: t('web.imp_sides_or') }]} />
    {ai === 'openrouter' && <div className="field-note">{t('web.imp_sides_or_model', aiModel || '')}</div>}
    {!aiOk && <Text size="xs" c="yellow.5">{t('web.imp_sides_missing', ai === 'codex' ? 'ChatGPT (Codex)' : 'OpenRouter')}</Text>}
    <UnstyledButton onClick={() => setOpen(!open)} aria-expanded={open}><Group gap={4}>
      {open ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}<Text size="xs">{t('web.imp_smp_task')}</Text></Group></UnstyledButton>
    <Collapse in={open}><Stack gap={4}>
      <Textarea size="xs" autosize minRows={4} maxRows={12} disabled={!!busy} aria-label={t('web.imp_smp_task')} value={brief || t('web.imp_smp_brief')}
        onChange={(e) => setBrief(e.currentTarget.value === t('web.imp_smp_brief') ? '' : e.currentTarget.value)} />
      <Text size="xs" c="dimmed">{t('web.imp_smp_task_help')}</Text>
      {brief && <Button size="compact-xs" variant="subtle" style={{ alignSelf: 'flex-start' }} disabled={!!busy} onClick={() => setBrief('')}>{t('web.imp_smp_task_reset')}</Button>}
    </Stack></Collapse>

    {cur ? <>
      <TextInput size="xs" disabled={!!busy} value={remark} placeholder={t('web.imp_smp_remark')} aria-label={t('web.imp_smp_remark')}
        onChange={(e) => setRemark(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === 'Enter' && remark.trim() && aiOk && !busy && !e.nativeEvent.isComposing) draw(true); }} />
      <Group gap={8} wrap="nowrap">
        {cur.head && <SegmentedControl size="xs" value={part} onChange={setPart} disabled={!!busy} data={['all', 'body', 'head'].map((v) => ({ value: v, label: t(`web.imp_smp_part_${v}`) }))} />}
        <Button size="xs" variant="default" disabled={!!busy || !aiOk} leftSection={<IconBrush size={14} />} onClick={() => draw(true)}>{t('web.imp_smp_redraw')}</Button>
      </Group></>
      : <Button disabled={!!busy || !aiOk} leftSection={<IconBrush size={16} />} onClick={() => draw(false)}>{t('web.imp_smp_draw')}</Button>}
    <Text size="xs" c="dimmed">{t('web.imp_smp_time')}</Text>
  </Stack>;
}

// The drawing on the stage: the figure and the head side by side, each opening large next to the views it was drawn from.
export function SampleStage({ item }: { item: SampleItem }) {
  const t = useT();
  return <div className="smp-stage">{[item.body, item.head].map((h) => h && (
    <div key={h.path}><ZoomImage src={h.path} group={[h.shots, h.path]} captions={[t('web.imp_smp_shots'), t('web.imp_smp_drawing')]} fit="contain" /></div>))}</div>;
}

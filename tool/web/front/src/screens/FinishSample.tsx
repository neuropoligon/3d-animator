import { useState } from 'react';
import { Alert, Button, Collapse, Group, Select, Stack, Text, Textarea, TextInput, UnstyledButton } from '@mantine/core';
import { IconBrush, IconCheck, IconChevronDown, IconChevronRight } from '@tabler/icons-react';
import { useLocalStorage } from '@mantine/hooks';
import { ZoomImage } from '../components/Zoom';

type Tr = (key: string, ...args: unknown[]) => string;
export type Painter = 'codex' | 'openrouter';
export type OrImage = { id: string; name: string; takes_pictures?: boolean };
export type Order = { painter: Painter; painter_model?: string; brief?: string };

// The reference: one button has it drawn (the app takes the piece from every side itself), and once it is there the user
// says whether the piece is corrected by it or it is drawn again.
export function SampleOrder({ tr, busy, main, sample, fits, ways, models, onNeedModels, onDraw, onAccept }: {
  tr: Tr; busy: boolean; main: boolean; models: OrImage[]; onNeedModels: () => void;
  sample: number; fits: boolean;   // (the last proposal, whether it lies on the model's views)
  onDraw: (o: Order, remark: string) => void; onAccept: () => void;
  ways?: { codex: boolean; openrouter: boolean; openrouter_image_model?: string; signed_out?: string[] };
}) {
  const [set, setSet] = useLocalStorage<{ painter: Painter; model?: string }>({ key: 'sf3d.finish.painter', defaultValue: { painter: 'codex' }, getInitialValueInEffect: false });
  const [brief, setBrief] = useLocalStorage<string>({ key: 'sf3d.finish.brief', defaultValue: '', getInitialValueInEffect: false });
  const [open, setOpen] = useState(false);
  const [remark, setRemark] = useState('');
  const model = set.model || ways?.openrouter_image_model;
  const has = !ways || ways[set.painter];
  const draw = () => { onDraw({ painter: set.painter, painter_model: set.painter === 'openrouter' ? model : undefined, brief: brief || undefined }, remark.trim()); setRemark(''); };
  return <Stack gap={8} className="fsample">
    {sample > 0 && <>
      {fits && <Button size="sm" disabled={busy} variant={main ? 'filled' : 'light'} leftSection={<IconCheck size={16} />} onClick={onAccept}>{tr('aiAccept')}</Button>}
      <TextInput size="xs" disabled={busy} value={remark} placeholder={tr('aiRemark')} title={tr('aiRemark')} aria-label={tr('aiRemark')}
        onChange={e => setRemark(e.currentTarget.value)} onKeyDown={e => { if (e.key === 'Enter' && remark.trim() && has && !e.nativeEvent.isComposing) draw(); }} />
      <Button size="xs" variant="light" disabled={busy || !has} leftSection={<IconBrush size={15} />} onClick={draw}>{tr('aiRedraw')}</Button>
    </>}
    <Select size="xs" label={tr('aiPainter')} allowDeselect={false} disabled={busy} value={set.painter}
      data={(['codex', 'openrouter'] as Painter[]).map(value => ({ value, label: (value === 'codex' ? 'Codex' : 'OpenRouter') + (ways && !ways[value] ? ` (${tr('aiMissing')})` : ''), disabled: !!ways && !ways[value] }))}
      onChange={v => v && setSet({ ...set, painter: v as Painter })} />
    {set.painter === 'openrouter' && <>
      <Select size="xs" searchable label={tr('aiModel')} allowDeselect={false} disabled={busy} value={model || null} limit={60} onDropdownOpen={onNeedModels}
        data={[...new Set([model || '', ...models.filter(m => m.takes_pictures).map(m => m.id)])].filter(Boolean)} onChange={v => v && setSet({ ...set, model: v })} />
      <Text size="xs" c="dimmed">{tr('aiPainterPaid')}</Text>
    </>}
    {set.painter === 'codex' && ways?.signed_out?.includes('codex') && <Alert color="yellow" p="xs"><Text size="xs">{tr('codexLogin')}</Text></Alert>}
    <UnstyledButton onClick={() => setOpen(!open)} aria-expanded={open}><Group gap={4}>
      {open ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}<Text size="xs">{tr('aiTask')}</Text></Group></UnstyledButton>
    <Collapse in={open}><Stack gap={4}>
      <Textarea size="xs" autosize minRows={4} maxRows={12} disabled={busy} aria-label={tr('aiTask')} value={brief || tr('aiBrief')}
        onChange={e => setBrief(e.currentTarget.value === tr('aiBrief') ? '' : e.currentTarget.value)} />
      <Text size="xs" c="dimmed">{tr('aiTaskHelp')}</Text>
      {brief && <Button size="compact-xs" variant="subtle" style={{ alignSelf: 'flex-start' }} disabled={busy} onClick={() => setBrief('')}>{tr('aiTaskReset')}</Button>}
    </Stack></Collapse>
    {!sample && <>
      <Button size="sm" variant={main ? 'filled' : 'light'} disabled={busy || !has} leftSection={<IconBrush size={16} />} onClick={draw}>{tr('aiSample')}</Button>
      <Text size="xs" c="dimmed">{tr('aiSampleHelp')}</Text>
    </>}
  </Stack>;
}

// A proposal of the artist in the talk; an earlier one can still be taken.
export function SampleCard({ tr, folder, pic, sheet, views, missing, last, busy, onAccept, onShow }: {
  tr: Tr; folder: string; pic: string; sheet?: string; views: string[]; missing: string[]; last: boolean; busy: boolean;
  onAccept: () => void; onShow: () => void;
}) {
  const src = folder + '/' + pic, was = sheet && folder + '/' + sheet;
  return <Stack gap={6} mt={6}>
    <div className="fchat-sample"><ZoomImage src={src} group={was ? [was, src] : [src]} captions={was ? [tr('aiShots'), tr('sample')] : [tr('sample')]} /></div>
    {views.length > 0 && missing.length > 0 && <Text size="xs" c="dimmed">{tr('aiNoView', missing.map(v => tr('aiSide_' + v)).join(', '))}</Text>}
    <Group gap={6}>
      <Button size="compact-xs" variant="light" onClick={onShow}>{tr('aiShow')}</Button>
      {views.length > 0 && !last && <Button size="compact-xs" variant="subtle" disabled={busy} onClick={onAccept}>{tr('aiAccept')}</Button>}
    </Group>
  </Stack>;
}

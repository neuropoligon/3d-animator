// Character → Animations → By description: a phrase in any language -> several takes of the movement on this character
// (NVIDIA Kimodo, tool/text_motion.py), the one that plays is added to him under its own name. The kept movements are a
// folder of their own: a tick puts one onto this character, the fitting room shows them all.
import { useEffect, useRef, useState } from 'react';
import { ActionIcon, Button, Checkbox, Collapse, Group, Modal, ScrollArea, SegmentedControl, Select, Slider, Stack, Text,
  Textarea, TextInput, Tooltip, UnstyledButton, useMantineColorScheme } from '@mantine/core';
import { useLocalStorage } from '@mantine/hooks';
import { IconTrash } from '@tabler/icons-react';
import { get, live, onTaskFinished, post, useStore } from '../api';
import { useI18n } from '../i18n';
import EditorFrame from '../components/EditorFrame';

interface Draft { text: string; en: string; seconds: number; loop: boolean; place: boolean; when: number; takes: { name: string; seconds: number }[] }
interface State {
  missing: string[]; home: string; translators: string[]; folder: string; longest: number;
  book: { id: string; text: string; seconds: number; loop: boolean }[];
  draft: Draft | null; kept: { name: string; text: string; label: string; loop: boolean; on: boolean }[];
}
const WHO: Record<string, string> = { claude: 'Claude', codex: 'Codex', openrouter: 'OpenRouter' };

export default function TextMotion({ id, rigged, running, playing }: { id: string; rigged: boolean; running: boolean; playing: string }) {
  const { t, lang } = useI18n();
  const { colorScheme } = useMantineColorScheme();
  const [st, setSt] = useState<State | null>(null);
  const [text, setText] = useState('');
  const [en, setEn] = useState('');
  const [seconds, setSeconds] = useState(3);
  const [loop, setLoop] = useState(false);
  const [place, setPlace] = useState(false);
  const [count, setCount] = useLocalStorage({ key: 'sf3d.tm_count', defaultValue: '3' });
  const [by, setBy] = useLocalStorage<string | null>({ key: 'sf3d.tm_by', defaultValue: null });
  const [showEn, setShowEn] = useState(false);
  const [name, setName] = useState('');
  const [bin, setBin] = useState<{ name: string; label: string } | null>(null);
  const doing = useStore(live, (s) => Object.values(s.tasks).find((x) => x.meta?.char === id && x.meta?.what === 'text_make' && x.status === 'running')?.last);
  const seen = useRef('');   // whose draft the fields were filled from

  const load = () => get<State>(`/api/anim/text/state?id=${encodeURIComponent(id)}`).then((r) => {
    if (idNow.current !== id) return;
    setSt(r);
    const key = `${id} ${r.draft?.when ?? ''}`;
    if (r.draft && seen.current !== key) {
      setText(r.draft.text); setEn(r.draft.en); setSeconds(r.draft.seconds); setLoop(r.draft.loop); setPlace(r.draft.place); setName('');
    }
    seen.current = key;
  }).catch(() => { if (idNow.current === id) setSt(null); });
  const idNow = useRef(id);
  idNow.current = id;
  useEffect(() => { setSt(null); setText(''); setEn(''); setName(''); load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => onTaskFinished((tk) => {
    if (tk.kind === 'char' && tk.meta?.char === id && String(tk.meta?.what).startsWith('text_')) load();
  }), [id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!st) return null;
  const d = st.draft;
  const take = d ? (d.takes.find((x) => x.name === playing) ?? d.takes[0]) : null;
  const takeNo = d && take ? d.takes.indexOf(take) + 1 : 0;
  const ready = !st.missing.length && rigged && !running;
  const engine = by && st.translators.includes(by) ? by : st.translators[0] ?? null;
  // another phrase: the old prompt is not its translation any more
  const say = (v: string) => { setText(v); setEn(''); };
  const make = (more: boolean) => post('/api/anim/text/make', { id, more, takes: Number(count), ...(more ? {} : { text, en, seconds, loop, place, engine }) });

  return (
    <div className="work two" style={{ flex: 1 }}>
      <div className="stage plainstage">
        {d ? <EditorFrame src={`/editor/textmotion?id=${encodeURIComponent(id)}&theme=${colorScheme}&lang=${lang}&v=${d.when}`} title={t('web.tm_takes')} />
          : <Text className="viewer-empty">{doing || t(st.missing.length ? 'web.tm_not_installed' : 'web.tm_no_draft')}</Text>}
      </div>
      <ScrollArea className="panel">
        <Stack gap="sm" p="sm">
          <div className="panel-title">{t('web.tm_title')}</div>
          <Textarea size="sm" label={t('web.tm_phrase')} placeholder={t('web.tm_phrase_ph')} value={text} autosize minRows={2} maxRows={6} maxLength={400}
            onChange={(e) => say(e.currentTarget.value)} />
          <Select size="sm" label={t('web.tm_example')} placeholder={t('web.tm_example_ph')} value={null}
            data={st.book.map((b) => ({ value: b.id, label: b.text }))}
            onChange={(v) => { const b = st.book.find((x) => x.id === v); if (b) { say(b.text); setSeconds(b.seconds); setLoop(b.loop); } }} />
          <Checkbox size="sm" label={t('web.tm_loop')} description={t('web.tm_loop_info')} checked={loop} onChange={(e) => setLoop(e.currentTarget.checked)} />
          {!loop && <>
            <div>
              <Text size="sm" fw={500}>{t('web.tm_seconds')}: {seconds}</Text>
              <Slider min={1} max={st.longest} step={0.5} value={seconds} onChange={setSeconds} label={null} aria-label={t('web.tm_seconds')} />
            </div>
            <Checkbox size="sm" label={t('web.tm_place')} description={t('web.tm_place_info')} checked={place} onChange={(e) => setPlace(e.currentTarget.checked)} />
          </>}
          <Group justify="space-between" wrap="nowrap">
            <Text size="sm" fw={500}>{t('web.tm_count')}</Text>
            <SegmentedControl size="xs" value={count} onChange={setCount} data={['1', '2', '3', '4', '6']} />
          </Group>
          <UnstyledButton onClick={() => setShowEn(!showEn)} aria-expanded={showEn}><Text size="sm" c="dimmed">{showEn ? '▾' : '▸'} {t('web.tm_en')}</Text></UnstyledButton>
          <Collapse in={showEn}>
            <Stack gap="xs">
              <Textarea size="sm" aria-label={t('web.tm_en')} description={t('web.tm_en_info')} value={en} autosize minRows={2} maxRows={6} maxLength={400}
                onChange={(e) => setEn(e.currentTarget.value)} />
              {st.translators.length > 1 && <Select size="sm" label={t('web.tm_by')} value={engine} allowDeselect={false} onChange={setBy}
                data={st.translators.map((k) => ({ value: k, label: k === 'local' ? t('web.tm_by_local') : WHO[k] ?? k }))} />}
            </Stack>
          </Collapse>
          <Button disabled={!ready || !(text.trim() || en.trim())} loading={running} onClick={() => make(false)}>{t('web.tm_make')}</Button>
          {doing && <div className="field-note">{doing}</div>}
          {st.missing.length > 0 && <div className="field-note">{t('web.tm_not_installed')}</div>}
          <div className="field-note">{t('web.tm_phrase_note')}</div>

          {d && take && <>
            <div className="panel-title" style={{ marginTop: 12 }}>{t('web.tm_chosen', t('web.tm_take', takeNo))}</div>
            <TextInput size="sm" label={t('web.tm_name')} description={t('web.tm_name_info')} value={name} maxLength={40} onChange={(e) => setName(e.currentTarget.value)} />
            <Group grow>
              <Button disabled={!rigged || running} onClick={() => post('/api/anim/text/keep', { id, take: take.name, name })}>{t('web.tm_keep')}</Button>
              <Button variant="default" disabled={!ready} onClick={() => make(true)}>{t('web.tm_more')}</Button>
            </Group>
          </>}

          <div className="panel-title" style={{ marginTop: 12 }}>{t('web.tm_kept')}</div>
          {st.kept.length ? <>
            <Stack gap={6}>{st.kept.map((c) => (
              <Group key={c.name} gap="xs" wrap="nowrap" align="flex-start">
                <Checkbox size="xs" style={{ flex: 1 }} checked={c.on} disabled={running || !rigged} label={`${c.text}${c.loop ? ' ⟳' : ''}`} description={c.name}
                  onChange={(e) => post('/api/anim/text/put', { id, name: c.name, on: e.currentTarget.checked })} />
                <Tooltip label={t('web.tm_bin')}><ActionIcon size="sm" variant="subtle" color="rust" disabled={running || !rigged} aria-label={`${t('web.tm_bin')}: ${c.text}`}
                  onClick={() => setBin(c)}><IconTrash size={14} /></ActionIcon></Tooltip>
              </Group>))}
            </Stack>
            <div className="field-note">{t('web.tm_kept_note')}</div>
          </> : <Text size="sm" c="dimmed">{t('web.tm_kept_none')}</Text>}
        </Stack>
      </ScrollArea>
      <Modal opened={!!bin} onClose={() => setBin(null)} title={t('web.tm_bin')} centered>
        <Stack>
          <Text size="sm">{t('web.tm_bin_ask', bin?.label ?? '')}</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setBin(null)}>{t('web.cancel')}</Button>
            <Button color="rust" onClick={() => { post('/api/anim/text/delete', { id, name: bin!.name }); setBin(null); }}>{t('web.tm_bin')}</Button>
          </Group>
        </Stack>
      </Modal>
    </div>
  );
}

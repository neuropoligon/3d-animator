// «Процедурная генерация брони → Комплект» (2026-12-27, the user: «сделать упор именно в комплект», «иконки чтобы было
// понятно что за предмет и из чего он», «кнопка сгенерировать комплект», «более заметной функции генерации текстуры …
// сразу под комплект»). On the left the sets as pictures; the character in the set stands in the editor's stage
// between; on the right what it is made of - each piece with its picture and materials -, the metal and leather, and one
// button that makes it all. Its texture, marks and emblems: the next step of the menu (EquipTexture.tsx).
import { useState } from 'react';
import { ActionIcon, Badge, Button, Checkbox, Group, Loader, Menu, Progress, ScrollArea, SegmentedControl, Stack, Text, Tooltip, UnstyledButton } from '@mantine/core';
import { IconAlertTriangle, IconArrowRight, IconBrush, IconCheck, IconDots, IconHammer, IconHanger, IconPalette, IconPencil, IconPlayerStop, IconPlus, IconShirt } from '@tabler/icons-react';
import { useI18n } from '../i18n';
import PieceIcon from '../components/PieceIcon';
import type { CatBlock } from './EquipSteps';
import { MaterialPicker, StylePic } from './EquipTexture';
import type { Kit, KitItem } from './useKit';

const pic = (name: string) => `/style-thumbs/${name}.webp`;

// ------------------------------------------------------------------ the sets
export function SetGallery({ kit, made }: { kit: Kit; made: Set<string> }) {
  const { t } = useI18n();
  const busy = kit.phase !== 'idle' && kit.phase !== 'build';
  return (
    <div className="eqs-gallery">
      <div className="eqs-cards">
        {kit.sets.map((s) => (
          <UnstyledButton key={s.set} className={'eqs-card' + (kit.set === s.set ? ' on' : '')} disabled={!kit.ready || busy} aria-pressed={kit.set === s.set} onClick={() => kit.choose(s.set)}>
            <img src={pic('set_' + s.set)} alt="" loading="lazy" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
            <span>{s.label}</span>
            {made.has(s.set) && <i title={t('web.set_card_made')}><IconCheck size={11} stroke={3} /></i>}
          </UnstyledButton>))}
        {!kit.sets.length && <Loader size="sm" m="md" />}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ one piece
function Piece({ x, i, kit, styles, edit }: { x: KitItem; i: number; kit: Kit; styles: { style: string; label: string }[]; edit: (i: number) => void }) {
  const { t } = useI18n();
  const idle = kit.phase === 'idle';
  const kind = t('ag.piece_' + x.piece);
  return (
    <div className={'eqs-piece' + (x.on ? '' : ' off')}>
      <Checkbox size="xs" checked={x.on} disabled={!idle} aria-label={kind} onChange={(e) => kit.show(i, e.currentTarget.checked)} />
      <div className="eqs-pic">{x.thumb ? <img src={x.thumb} alt="" /> : <PieceIcon piece={x.piece} style={x.style} size={40} />}</div>
      <div className="eqs-name">
        <Text size="sm" fw={600} lh={1.2}>{kind}</Text>
        {x.error ? <Text size="xs" c="rust.4" lineClamp={2} title={x.error}>{x.error}</Text>
          : <div className="eqs-of">{(x.of || []).map((m) => <span key={m.slot}><i style={{ background: m.color }} />{m.label}</span>)}</div>}
      </div>
      {x.state === 'making' ? <Loader size={16} /> : x.state === 'queued' ? <Text size="xs" c="dimmed">{t('web.set_queued')}</Text>
        : x.state === 'made' ? <Tooltip label={t('web.set_piece_made')}><IconCheck size={16} color="var(--mantine-color-patina-4)" /></Tooltip>
        : x.state === 'failed' ? <IconAlertTriangle size={16} color="var(--mantine-color-rust-4)" /> : null}
      <Tooltip label={t('web.set_edit')}><ActionIcon variant="subtle" color="gray" disabled={!idle || !x.item} aria-label={t('web.set_edit')} onClick={() => edit(i)}><IconPencil size={16} /></ActionIcon></Tooltip>
      <Menu position="bottom-end" withinPortal disabled={!idle}>
        <Menu.Target><ActionIcon variant="subtle" color="gray" disabled={!idle} aria-label={t('web.set_swap')}><IconDots size={16} /></ActionIcon></Menu.Target>
        <Menu.Dropdown mah={420} style={{ overflowY: 'auto' }}>
          <Menu.Label>{t('web.set_swap')}</Menu.Label>
          {styles.map((s) => (
            <Menu.Item key={s.style} onClick={() => kit.swap(i, s.style, s.label)} leftSection={<StylePic piece={x.piece} style={s.style} size={34} />}
              rightSection={s.style === x.style ? <IconCheck size={14} /> : null}>{s.label}</Menu.Item>))}
        </Menu.Dropdown>
      </Menu>
    </div>
  );
}

// ------------------------------------------------------------------ the right side
export function SetPanel({ kit, catalog, edit, toFitting, toTexture }: { kit: Kit; catalog: CatBlock[]; edit: (i: number) => void; toFitting: () => void; toTexture: () => void }) {
  const { t } = useI18n();
  const [keep, setKeep] = useState(false);
  const [tab, setTab] = useState('pieces');
  // a piece added comes in this set's own style where it has one
  const first = (piece: string) => { const l = kit.styles[piece] || []; return l.find((s) => s.style === kit.set) || l[0]; };
  const now = kit.sets.find((s) => s.set === kit.set);
  const idle = kit.phase === 'idle';
  if (!now) return <aside className="panel eqs-panel"><Stack p="md" gap="xs"><Text fw={600}>{t('web.set_pick_title')}</Text><Text size="sm" c="dimmed">{t('web.set_pick_text')}</Text></Stack></aside>;
  const n = kit.items.filter((x) => x.on && x.state !== 'failed').length;
  const has = new Set(kit.items.map((x) => x.piece));
  const base = now.look || {};
  const working = kit.phase === 'build' ? t('web.set_building', Math.min(kit.step.done + 1, kit.step.total), kit.step.total, kit.step.what ? t('ag.piece_' + kit.step.what) : '')
    : kit.phase === 'make' ? t('web.set_making', kit.step.done, kit.step.total) : kit.phase === 'paint' ? t('web.set_painting', kit.step.done + 1, kit.step.total, kit.step.what)
    : kit.phase === 'texture' ? t('web.set_drawing') : '';
  return (
    <aside className="panel eqs-panel">
      <div className="eqs-head">
        <Group justify="space-between" wrap="nowrap"><Text className="panel-title">{now.label}</Text>
          <Badge variant="light" color="gray" style={{ flex: 'none' }}>{t('web.set_count', kit.items.filter((x) => x.on).length)}</Badge></Group>
        <SegmentedControl fullWidth size="sm" value={tab} onChange={setTab} data={[
          { value: 'pieces', label: <span className="eqs-tab"><IconShirt size={16} />{t('web.set_tab_pieces')}</span> },
          { value: 'look', label: <span className="eqs-tab"><IconPalette size={16} />{t('web.set_tab_look')}</span> }]} />
      </div>
      <ScrollArea className="eqs-scroll" type="auto">
        <Stack p="sm" pt={4} gap="sm" display={tab === 'pieces' ? undefined : 'none'}>
          <div className="eqs-pieces">
            {kit.items.map((x, i) => (
              <Piece key={i} x={x} i={i} kit={kit} edit={edit} styles={kit.styles[x.piece] || []} />))}
          </div>
          <Menu position="bottom-start" withinPortal disabled={!idle}>
            <Menu.Target><Button size="compact-sm" variant="subtle" color="gray" leftSection={<IconPlus size={14} />} disabled={!idle} style={{ alignSelf: 'flex-start' }}>{t('web.set_add')}</Button></Menu.Target>
            <Menu.Dropdown mah={440} style={{ overflowY: 'auto' }}>
              {catalog.filter((b) => !b.hair).map((b) => {
                const l = b.items.filter((c) => !c.style && !has.has(c.piece) && first(c.piece));
                return l.length ? <div key={b.title}><Menu.Label>{b.title}</Menu.Label>
                  {l.map((c) => { const s = first(c.piece); return <Menu.Item key={c.piece} leftSection={<StylePic piece={c.piece} style={s.style} size={34} />} onClick={() => kit.add({ piece: c.piece, style: s.style, label: c.label })}>{c.label}</Menu.Item>; })}</div> : null;
              })}
            </Menu.Dropdown>
          </Menu>
        </Stack>
        <Stack p="sm" pt={4} gap="md" display={tab === 'look' ? undefined : 'none'}>
          <MaterialPicker kit={kit} look={{ ...base, ...kit.look }} reset={Object.keys(kit.look).length > 0 ? () => kit.setLook(null) : null} />
          <Button variant="light" leftSection={<IconBrush size={16} />} rightSection={<IconArrowRight size={16} />} onClick={toTexture}>{t('web.set_more_texture')}</Button>
          <Text size="xs" c="dimmed" mt={-8}>{t('web.set_more_texture_about')}</Text>
        </Stack>
      </ScrollArea>
      <div className="eqs-foot">
        {!idle && <Group gap={8} wrap="nowrap"><div style={{ flex: 1, minWidth: 0 }}><Text size="xs" role="status">{working}</Text>
          <Progress size="sm" mt={4} value={kit.step.total && kit.phase !== 'texture' ? Math.min(100, (100 * (kit.step.done + 0.3)) / kit.step.total) : 100} animated striped={kit.phase === 'texture'} /></div>
          {kit.phase !== 'texture' && <Tooltip label={t('web.set_stop')}><ActionIcon variant="light" color="gray" aria-label={t('web.set_stop')} onClick={kit.stop}><IconPlayerStop size={16} /></ActionIcon></Tooltip>}</Group>}
        {idle && kit.done.length > 0 && <Group gap={8} justify="space-between" wrap="nowrap"><Text size="xs" c="patina.3">{t('web.set_done', kit.done.length)}</Text>
          <Group gap={6} wrap="nowrap"><Button size="compact-sm" variant="light" leftSection={<IconBrush size={14} />} onClick={toTexture}>{t('web.set_to_texture')}</Button>
            <Button size="compact-sm" variant="light" leftSection={<IconHanger size={14} />} onClick={toFitting}>{t('web.set_to_fitting')}</Button></Group></Group>}
        <Button fullWidth size="md" leftSection={<IconHammer size={18} />} disabled={!idle || !n} onClick={() => kit.make(keep)}>{t('web.set_make', n)}</Button>
        <Checkbox size="xs" checked={keep} disabled={!idle} onChange={(e) => setKeep(e.currentTarget.checked)} label={t('web.set_keep')} />
      </div>
    </aside>
  );
}

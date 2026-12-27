// «Процедурная генерация брони → Комплект» (2026-12-27, the user: «сделать упор именно в комплект», «иконки чтобы было
// понятно что за предмет и из чего он», «кнопка сгенерировать комплект», «более заметной функции генерации текстуры …
// сразу под комплект»). On the left the sets as pictures; the character in the set stands in the editor's stage
// between; on the right what it is made of - each piece with its picture and materials -, the metal and leather, the
// texture, and one button that makes it all.
import { useEffect, useState, type CSSProperties } from 'react';
import { ActionIcon, Badge, Button, Checkbox, ColorInput, FileButton, Group, Loader, Menu, Progress, ScrollArea, SegmentedControl, Select, Slider, Stack, Text, Textarea, TextInput, Tooltip, UnstyledButton } from '@mantine/core';
import { IconAlertTriangle, IconBrush, IconCheck, IconDots, IconHammer, IconHanger, IconPencil, IconPhotoPlus, IconPlayerStop, IconPlus, IconSearch, IconShirt, IconSparkles, IconX } from '@tabler/icons-react';
import { get, upload } from '../api';
import { useI18n } from '../i18n';
import PieceIcon from '../components/PieceIcon';
import type { CatBlock } from './EquipSteps';
import type { Kit, KitItem, LibMat } from './useKit';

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

// a style's own picture; its place on the body where there is none
export function StylePic({ piece, style, size }: { piece: string; style: string | null; size: number }) {
  const [no, setNo] = useState(false);
  if (no) return <PieceIcon piece={piece} style={style} size={size} />;
  return <img className="eqs-stylepic" src={pic(style ? `piece_${piece}_${style}` : `piece_${piece}`)} width={size} height={size} alt="" loading="lazy" onError={() => setNo(true)} />;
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

// ------------------------------------------------------------------ the texture of the whole set
const SEARCHES: Record<string, string[]> = { plate: ['metal', 'steel', 'rust', 'bronze', 'scratched'], strap: ['leather', 'fabric', 'fur'], quilt: ['fabric', 'wool', 'linen'] };
type Ways = { codex: boolean; openrouter: boolean; signed_out?: string[] };
type OrImage = { id: string; name?: string };
function Engine({ value, set, ways, models }: { value: string; set: (v: string) => void; ways: Ways | null; models: OrImage[] }) {
  const { t } = useI18n();
  return <>
    <Select size="xs" label={t('web.set_engine')} allowDeselect={false} searchable value={value} onChange={(v) => v && set(v)}
      data={[{ value: 'codex', label: 'Codex' + (ways && !ways.codex ? ` (${t('web.set_engine_none')})` : ''), disabled: !!ways && !ways.codex },
        ...models.map((m) => ({ value: m.id, label: 'OpenRouter: ' + (m.name || m.id), disabled: !!ways && !ways.openrouter }))]} />
    <Text size="xs" c="dimmed">{t(value === 'codex' ? 'web.set_engine_codex' : 'web.set_engine_paid')}</Text>
  </>;
}

function SetTexture({ kit }: { kit: Kit }) {
  const { t } = useI18n();
  const [way, setWay] = useState('draw');
  const [slot, setSlot] = useState('plate');
  const [q, setQ] = useState('');
  const [found, setFound] = useState<LibMat[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [getting, setGetting] = useState('');
  const [want, setWant] = useState('');
  const [kinds, setKinds] = useState<string[]>(['plate']);
  const [refs, setRefs] = useState<{ name: string; path: string }[]>([]);
  const [model, setModel] = useState('codex');
  const [ways, setWays] = useState<Ways | null>(null);
  const [models, setModels] = useState<OrImage[]>([]);
  useEffect(() => {
    get<Ways>('/api/equip/finish/engines').then(setWays).catch(() => {});
    get<{ image: OrImage[] }>('/api/settings/openrouter_models').then((r) => setModels(r.image || [])).catch(() => {});
  }, []);
  const idle = kit.phase === 'idle';
  const toPaint = kit.done.filter((k) => kit.items.some((x) => x.item === k && x.on)).length;
  const search = async (text: string, source = 'ambientcg') => {
    setQ(source === 'custom' ? '' : text);
    setSearching(true);
    try { setFound(await kit.cmd<LibMat[]>('lib', text, source)); } catch { setFound([]); } finally { setSearching(false); }
  };
  const use = async (m: LibMat) => {
    setGetting(m.id);
    try {
      const got = await kit.cmd<LibMat>('libGet', { source: m.source, id: m.id, size_cm: m.size_cm });
      kit.setLook({ libmat: { ...(kit.look.libmat || {}), [slot]: got } });
    } finally { setGetting(''); }
  };
  const drop = (k: string) => { const l = { ...(kit.look.libmat || {}) }; delete l[k]; kit.setLook({ libmat: Object.keys(l).length ? l : undefined }); };
  const on = Object.entries(kit.look.libmat || {});
  const names: Record<string, string> = { plate: t('web.set_slot_plate'), strap: t('web.set_slot_strap'), quilt: t('web.set_slot_quilt') };
  return (
    <section className="eqs-tex">
      <Group gap={8} wrap="nowrap"><IconBrush size={18} color="var(--mantine-color-ember-5)" /><Text fw={600}>{t('web.set_texture')}</Text></Group>
      <SegmentedControl size="xs" fullWidth value={way} onChange={setWay}
        data={[{ value: 'draw', label: t('web.set_way_draw') }, { value: 'lib', label: t('web.set_way_lib') }, { value: 'paint', label: t('web.set_way_paint') }]} />
      <Text size="xs" c="dimmed">{t(`web.set_way_${way}_about`)}</Text>
      {on.length > 0 && <Group gap={6}>{on.map(([k, m]) => (
        <span key={k} className="eqs-chip">{names[k] || k}: {m.name}<ActionIcon size={16} variant="subtle" color="gray" aria-label={t('web.set_tex_off')} onClick={() => drop(k)}><IconX size={12} /></ActionIcon></span>))}</Group>}
      {way === 'lib' && <>
        <Group gap={6} wrap="nowrap" align="flex-end">
          <Select size="xs" style={{ flex: 1 }} label={t('web.set_slot')} allowDeselect={false} value={slot} onChange={(v) => { if (v) { setSlot(v); setFound(null); } }}
            data={Object.entries(names).map(([value, label]) => ({ value, label }))} />
          <TextInput size="xs" style={{ flex: 1.3 }} label={t('web.set_search')} value={q} onChange={(e) => setQ(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === 'Enter') void search(q); }}
            rightSection={<ActionIcon size="sm" variant="subtle" color="gray" aria-label={t('web.set_search')} onClick={() => search(q)}><IconSearch size={14} /></ActionIcon>} />
        </Group>
        <Group gap={4}>
          {SEARCHES[slot].map((w) => <Button key={w} size="compact-xs" variant="default" onClick={() => search(w)}>{t('web.set_find_' + w)}</Button>)}
          <Button size="compact-xs" variant="light" onClick={() => search('', 'custom')}>{t('web.set_mine')}</Button>
        </Group>
        {searching ? <Loader size="sm" /> : found && (found.length ? <div className="eqs-lib">{found.map((m) => (
          <UnstyledButton key={m.source + m.id} disabled={!idle || !!getting} title={m.name} className={(kit.look.libmat || {})[slot]?.id === m.id ? 'on' : ''} onClick={() => use(m)}>
            <img src={m.thumb} alt={m.name} loading="lazy" />{getting === m.id && <Loader size={18} />}</UnstyledButton>))}</div>
          : <Text size="xs" c="dimmed">{t('web.set_nothing')}</Text>)}
      </>}
      {way !== 'lib' && <>
        <Textarea size="xs" autosize minRows={2} maxRows={6} label={t('web.set_want')} placeholder={t('web.set_want_ph')} value={want} onChange={(e) => setWant(e.currentTarget.value)} />
        {way === 'draw' && <>
          <Group gap="md">{['plate', 'strap', 'quilt'].map((k) => <Checkbox key={k} size="xs" label={names[k]} checked={kinds.includes(k)}
            onChange={(e) => { const v = e.currentTarget.checked; setKinds((l) => (v ? [...l, k] : l.filter((x) => x !== k))); }} />)}</Group>
          <Group gap={6}>
            <FileButton accept="image/*" multiple onChange={async (l) => { if (l.length) setRefs((await upload(l)).slice(0, 3)); }}>
              {(p) => <Button {...p} size="compact-xs" variant="default" leftSection={<IconPhotoPlus size={14} />}>{t('web.set_ref')}</Button>}
            </FileButton>
            {refs.map((r) => <span key={r.path} className="eqs-chip">{r.name}<ActionIcon size={16} variant="subtle" color="gray" aria-label={t('web.set_tex_off')} onClick={() => setRefs((l) => l.filter((x) => x.path !== r.path))}><IconX size={12} /></ActionIcon></span>)}
          </Group>
        </>}
        <Engine value={model} set={setModel} ways={ways} models={models} />
        {way === 'draw'
          ? <Button size="xs" variant="light" leftSection={<IconSparkles size={16} />} loading={kit.phase === 'texture'} disabled={!idle || !kinds.length} onClick={() => kit.texture({ kinds, want, model, refs: refs.map((r) => r.path) })}>{t('web.set_draw_go')}</Button>
          : <><Button size="xs" variant="light" leftSection={<IconSparkles size={16} />} loading={kit.phase === 'paint'} disabled={!idle || !toPaint} onClick={() => kit.paint({ want, model })}>{t('web.set_paint_go', kit.done.length ? toPaint : kit.items.filter((x) => x.on).length)}</Button>
            {!kit.done.length && <Text size="xs" c="dimmed">{t('web.set_paint_first')}</Text>}</>}
      </>}
    </section>
  );
}

// ------------------------------------------------------------------ the right side
export function SetPanel({ kit, catalog, edit, toFitting }: { kit: Kit; catalog: CatBlock[]; edit: (i: number) => void; toFitting: () => void }) {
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
  const material = kit.look.material ?? base.material;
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
          { value: 'look', label: <span className="eqs-tab"><IconBrush size={16} />{t('web.set_tab_look')}</span> }]} />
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
          <section className="eqs-mat">
            <Group justify="space-between"><Text fw={600}>{t('web.set_material')}</Text>
              {Object.keys(kit.look).length > 0 && <Button size="compact-xs" variant="subtle" color="gray" disabled={!idle} onClick={() => kit.setLook(null)}>{t('web.set_as_designed')}</Button>}</Group>
            <div className="eqs-swatches">
              {kit.metals.map((m) => (
                <Tooltip key={m.id} label={m.label} openDelay={300}><UnstyledButton disabled={!idle} aria-label={m.label} aria-pressed={material === m.id}
                  className={(m.metal ? 'metal' : '') + (material === m.id ? ' on' : '')} style={{ '--sw': m.color } as CSSProperties} onClick={() => kit.setLook({ material: m.id })} /></Tooltip>))}
            </div>
            <Text size="xs" c="dimmed">{kit.metals.find((m) => m.id === material)?.label}</Text>
            <Group grow gap={8}>
              <ColorInput size="xs" format="hex" withEyeDropper={false} label={t('web.set_leather')} disabled={!idle} value={kit.look.tint ?? base.tint ?? ''} onChange={(v) => { if (/^#[0-9a-f]{6}$/i.test(v)) kit.setLook({ tint: v }); }} />
              <ColorInput size="xs" format="hex" withEyeDropper={false} label={t('web.set_cloth')} disabled={!idle} value={kit.look.cloth ?? base.cloth ?? ''} onChange={(v) => { if (/^#[0-9a-f]{6}$/i.test(v)) kit.setLook({ cloth: v }); }} />
            </Group>
            <div><Text size="xs" fw={500}>{t('web.set_wear')}</Text>
              <Slider size="sm" min={0} max={1} step={0.05} disabled={!idle} thumbLabel={t('web.set_wear')} label={(v) => Math.round(v * 100) + ' %'} value={kit.look.wear ?? base.wear ?? 0.25} onChange={(v) => kit.setLook({ wear: v })} /></div>
          </section>
          <SetTexture kit={kit} />
        </Stack>
      </ScrollArea>
      <div className="eqs-foot">
        {!idle && <Group gap={8} wrap="nowrap"><div style={{ flex: 1, minWidth: 0 }}><Text size="xs" role="status">{working}</Text>
          <Progress size="sm" mt={4} value={kit.step.total && kit.phase !== 'texture' ? Math.min(100, (100 * (kit.step.done + 0.3)) / kit.step.total) : 100} animated striped={kit.phase === 'texture'} /></div>
          {kit.phase !== 'texture' && <Tooltip label={t('web.set_stop')}><ActionIcon variant="light" color="gray" aria-label={t('web.set_stop')} onClick={kit.stop}><IconPlayerStop size={16} /></ActionIcon></Tooltip>}</Group>}
        {idle && kit.done.length > 0 && <Group gap={8} justify="space-between" wrap="nowrap"><Text size="xs" c="patina.3">{t('web.set_done', kit.done.length)}</Text>
          <Button size="compact-sm" variant="light" leftSection={<IconHanger size={14} />} onClick={toFitting}>{t('web.set_to_fitting')}</Button></Group>}
        <Button fullWidth size="md" leftSection={<IconHammer size={18} />} disabled={!idle || !n} onClick={() => kit.make(keep)}>{t('web.set_make', n)}</Button>
        <Checkbox size="xs" checked={keep} disabled={!idle} onChange={(e) => setKeep(e.currentTarget.checked)} label={t('web.set_keep')} />
      </div>
    </aside>
  );
}

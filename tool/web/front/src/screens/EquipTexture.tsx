// «Текстура брони» (2026-12-28, the user: «варианты … как изменить текстуру, всякие царапины, пятна, эмблемы … а так же
// есть функционал изменения текстуры комплекта, мы можем это сделать как отдельный пункт меню … после процедурной
// генерации»). On the left what is textured: the set just put on, the sets and pieces made before; between them the
// character in it; on the right the whole set or one piece of it, and four tabs: the material, the marks of use, an
// emblem, a texture by an image model. Everything is shown at once; «Apply» makes again only what changed.
import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { ActionIcon, Badge, Button, Checkbox, ColorInput, FileButton, Group, Loader, Modal, Progress, ScrollArea, SegmentedControl, Select, Slider, Stack, Text, Textarea, TextInput, Tooltip, UnstyledButton } from '@mantine/core';
import { IconArrowsShuffle, IconBlur, IconBrush, IconBucketDroplet, IconCheck, IconCircleDashed, IconDroplet, IconEraser, IconFlame, IconHammer, IconHanger, IconMountain, IconPalette, IconPhotoPlus, IconPlayerStop, IconRubberStamp, IconSearch, IconShield, IconSlashes, IconSparkles, IconStack2, IconTool, IconX } from '@tabler/icons-react';
import { get, upload } from '../api';
import { useI18n } from '../i18n';
import PieceIcon from '../components/PieceIcon';
import type { MadeRow } from './EquipSteps';
import { MARKS, mainLook, type Brush, type Emblem, type Kit, type LibMat, type Look, type Wear } from './useKit';

const pic = (name: string) => `/style-thumbs/${name}.webp`;

// a style's own picture; its place on the body where there is none
export function StylePic({ piece, style, size }: { piece: string; style: string | null; size: number }) {
  const [no, setNo] = useState(false);
  if (no) return <PieceIcon piece={piece} style={style} size={size} />;
  return <img className="eqs-stylepic" src={pic(style ? `piece_${piece}_${style}` : `piece_${piece}`)} width={size} height={size} alt="" loading="lazy" onError={() => setNo(true)} />;
}

// ------------------------------------------------------------------ what is textured
export function TexGallery({ kit, rows, toCatalog, toFinish }: { kit: Kit; rows: MadeRow[]; toCatalog: () => void; toFinish: () => void }) {
  const { t } = useI18n();
  const { groups, singles, others } = useMemo(() => {
    // of a set the newest of each kind; its other variants and the pieces of no set stand alone
    const g = new Map<string, Map<string, MadeRow>>(), one: MadeRow[] = [];
    const mine = rows.filter((r) => r.editable && r.piece).sort((a, b) => b.when - a.when);
    for (const r of mine) {
      const s = r.set ? g.get(r.set) ?? g.set(r.set, new Map()).get(r.set)! : null;
      if (s && !s.has(r.piece!)) s.set(r.piece!, r); else one.push(r);
    }
    for (const [k, s] of g) if (s.size < 2) { one.push(...s.values()); g.delete(k); }
    return { groups: [...g], singles: one.sort((a, b) => a.label.localeCompare(b.label)), others: rows.filter((r) => !r.editable).length };
  }, [rows]);
  const off = !kit.ready || kit.phase !== 'idle';
  const label = (s: string) => kit.sets.find((x) => x.set === s)?.label || s;
  // (as the set itself lists them: from the head down)
  const inOrder = (s: string, l: MadeRow[]) => { const p = (kit.sets.find((x) => x.set === s)?.pieces || []).map((x) => x.piece), at = (r: MadeRow) => (p.includes(r.piece!) ? p.indexOf(r.piece!) : 99); return l.sort((a, b) => at(a) - at(b)); };
  const fresh = kit.set && kit.items.some((x) => x.on && !x.again);   // (put on in the generation, not made yet)
  const on = (key: string) => (kit.opened ? kit.opened.key === key : !!kit.set && !fresh && key === 'set:' + kit.set);
  const none = !groups.length && !singles.length && !kit.set;
  // what was changed and not applied would be lost with the set: asked first
  const [ask, setAsk] = useState<(() => void) | null>(null);
  const lost = kit.opened ? kit.items.filter((x, i) => x.on && (x.state === 'new' || (kit.one?.i === i && kit.one.changed))).length : fresh && (kit.ui.wear || kit.ui.emblem || Object.keys(kit.look).length) ? kit.items.filter((x) => x.on).length : 0;
  const go = (f: () => void) => { if (lost) setAsk(() => f); else f(); };
  return (
    <div className="eqs-gallery">
      {!kit.ready && <Loader size="sm" m="md" />}
      {(groups.length > 0 || fresh) && <>
        <Text className="eqt-cap">{t('web.tex_sets')}</Text>
        <div className="eqs-cards">
          {fresh && <div className="eqs-card on"><img src={pic('set_' + kit.set)} alt="" /><span>{label(kit.set!)}<small>{t('web.tex_now')}</small></span></div>}
          {groups.map(([s, l]) => (
            <UnstyledButton key={s} className={'eqs-card' + (on('set:' + s) ? ' on' : '')} disabled={off} aria-pressed={on('set:' + s)}
              onClick={() => { if (!on('set:' + s)) go(() => void kit.open('set:' + s, label(s), inOrder(s, [...l.values()]).map((r) => r.item))); }}>
              <img src={pic('set_' + s)} alt="" loading="lazy" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
              <span>{label(s)}<small>{t('web.set_count', l.size)}</small></span>
            </UnstyledButton>))}
        </div></>}
      {singles.length > 0 && <>
        <Text className="eqt-cap">{t('web.tex_singles')}</Text>
        <div className="eqt-singles">{singles.map((r) => (
          <UnstyledButton key={r.item} className={on('item:' + r.item) ? 'on' : ''} disabled={off} aria-pressed={on('item:' + r.item)} title={r.item}
            onClick={() => { if (!on('item:' + r.item)) go(() => void kit.open('item:' + r.item, r.label, [r.item])); }}>
            <StylePic piece={r.piece!} style={r.style} size={36} /><span>{r.label}<small>{r.item}</small></span></UnstyledButton>))}
        </div></>}
      {kit.ready && none && <Stack p="md" gap="xs" align="flex-start"><Text size="sm" c="dimmed">{t('web.tex_none')}</Text>
        <Button size="compact-sm" variant="light" onClick={toCatalog}>{t('web.eq_open_catalog')}</Button></Stack>}
      {others > 0 && <Stack p="sm" gap={6} align="flex-start"><Text size="xs" c="dimmed">{t('web.tex_other')}</Text>
        <Button size="compact-xs" variant="default" onClick={toFinish}>{t('finish.title')}</Button></Stack>}
      <Modal opened={!!ask} onClose={() => setAsk(null)} centered size="sm" title={<Text fw={700}>{t('web.tex_lost_title')}</Text>}>
        <Text size="sm">{t('web.tex_lost_text', lost)}</Text>
        <Group justify="flex-end" gap={8} mt="md"><Button variant="default" onClick={() => { const f = ask; setAsk(null); f?.(); }}>{t('web.tex_lost_go')}</Button>
          <Button data-autofocus onClick={() => setAsk(null)}>{t('web.tex_lost_stay')}</Button></Group>
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ the material
export function MaterialPicker({ kit, look, reset, was }: { kit: Kit; look: Look; reset: (() => void) | null; was?: boolean }) {
  const { t } = useI18n();
  const idle = kit.phase === 'idle', material = look.made_mat || look.material;
  const colour = (k: 'tint' | 'cloth', label: string) => <ColorInput size="xs" format="hex" withEyeDropper={false} label={label} disabled={!idle} value={look[k] ?? ''}
    onChange={(v) => { if (/^#[0-9a-f]{6}$/i.test(v) && v.toLowerCase() !== (look[k] || '').toLowerCase()) kit.setLook({ [k]: v }); }} />;
  return (
    <section className="eqs-mat">
      <Group justify="space-between"><Text fw={600}>{t(kit.one ? 'web.tex_material_one' : 'web.set_material')}</Text>
        {reset && <Button size="compact-xs" variant="subtle" color="gray" disabled={!idle} onClick={reset}>{t(was ? 'web.tex_as_was' : 'web.set_as_designed')}</Button>}</Group>
      <div className="eqs-swatches">
        {kit.metals.map((m) => (
          <Tooltip key={m.id} label={m.label} openDelay={300}><UnstyledButton disabled={!idle} aria-label={m.label} aria-pressed={material === m.id}
            className={(m.metal ? 'metal' : '') + (material === m.id ? ' on' : '')} style={{ '--sw': m.color } as CSSProperties} onClick={() => kit.setLook({ material: m.id })} /></Tooltip>))}
      </div>
      <Text size="xs" c="dimmed">{kit.metals.find((m) => m.id === material)?.label}</Text>
      <Group grow gap={8}>{colour('tint', t('web.set_leather'))}{colour('cloth', t('web.set_cloth'))}</Group>
      <div><Text size="xs" fw={500}>{t('web.set_wear')}</Text>
        <Slider size="sm" min={0} max={1} step={0.05} disabled={!idle} thumbLabel={t('web.set_wear')} label={(v) => Math.round(v * 100) + ' %'} value={look.wear ?? 0.25} onChange={(v) => kit.setLook({ wear: v })} /></div>
    </section>
  );
}

const SEARCHES: Record<string, string[]> = { plate: ['metal', 'steel', 'rust', 'bronze', 'scratched'], strap: ['leather', 'fabric', 'fur'], quilt: ['fabric', 'wool', 'linen'] };
function useSlots(): Record<string, string> { const { t } = useI18n(); return { plate: t('web.set_slot_plate'), strap: t('web.set_slot_strap'), quilt: t('web.set_slot_quilt') }; }
// the ready-made materials that are on: a cross takes one off
function LibChips({ kit, look }: { kit: Kit; look: Look }) {
  const { t } = useI18n(), names = useSlots(), on = Object.entries(look.libmat || {});
  const drop = (k: string) => { const l = { ...look.libmat }; delete l[k]; kit.setLook({ libmat: l }); };
  return on.length ? <Group gap={6}>{on.map(([k, m]) => (
    <span key={k} className="eqs-chip">{names[k] || k}: {m.name}<ActionIcon size={16} variant="subtle" color="gray" disabled={kit.phase !== 'idle'} aria-label={t('web.set_tex_off')} onClick={() => drop(k)}><IconX size={12} /></ActionIcon></span>))}</Group> : null;
}
function Library({ kit, look }: { kit: Kit; look: Look }) {
  const { t } = useI18n(), names = useSlots();
  const [slot, setSlot] = useState('plate');
  const [q, setQ] = useState('');
  const [found, setFound] = useState<LibMat[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [getting, setGetting] = useState('');
  const idle = kit.phase === 'idle';
  const search = async (text: string, source = 'ambientcg') => {
    setQ(source === 'custom' ? '' : text);
    setSearching(true);
    try { setFound(await kit.cmd<LibMat[]>('lib', text, source)); } catch { setFound([]); } finally { setSearching(false); }
  };
  const use = async (m: LibMat) => {
    setGetting(m.id);
    try {
      const got = await kit.cmd<LibMat>('libGet', { source: m.source, id: m.id, size_cm: m.size_cm });
      kit.setLook({ libmat: { ...(look.libmat || {}), [slot]: got } });
    } finally { setGetting(''); }
  };
  return (
    <section className="eqs-tex">
      <Text fw={600}>{t('web.tex_lib')}</Text>
      <Text size="xs" c="dimmed">{t(kit.one ? 'web.tex_lib_one' : 'web.set_way_lib_about')}</Text>
      <LibChips kit={kit} look={look} />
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
        <UnstyledButton key={m.source + m.id} disabled={!idle || !!getting} title={m.name} className={(look.libmat || {})[slot]?.id === m.id ? 'on' : ''} onClick={() => use(m)}>
          <img src={m.thumb} alt={m.name} loading="lazy" />{getting === m.id && <Loader size={18} />}</UnstyledButton>))}</div>
        : <Text size="xs" c="dimmed">{t('web.set_nothing')}</Text>)}
    </section>
  );
}

// ------------------------------------------------------------------ the tools of the hand (one piece)
function Pull({ label, value, min, max, step, show, onChange, off }: { label: string; value: number; min: number; max: number; step: number; show: (v: number) => string; onChange: (v: number) => void; off?: boolean }) {
  return <div><Group justify="space-between"><Text size="xs" fw={500}>{label}</Text><Text size="xs" c="dimmed">{show(value)}</Text></Group>
    <Slider size="sm" min={min} max={max} step={step} disabled={off} label={null} thumbLabel={label} value={value} onChange={onChange} /></div>;
}
const pct = (v: number) => Math.round(v * 100) + ' %';
const deg = (v: number) => Math.round(v) + '°';
function Seg<T extends string>({ value, set, data }: { value: T | null; set: (v: T) => void; data: { value: T; label: ReactNode; tip?: string }[] }) {
  return <div className="eqt-seg">{data.map((d) => <UnstyledButton key={d.value} className={value === d.value ? 'on' : ''} aria-pressed={value === d.value} title={d.tip} onClick={() => set(d.value)}>{d.label}</UnstyledButton>)}</div>;
}
const LOOKS = ['paint', 'gold', 'silver', 'rust', 'soot', 'blood', 'mud'];

function HandMarks({ kit, brush }: { kit: Kit; brush: Brush }) {
  const { t } = useI18n();
  const tools: [Brush['fill'], ReactNode, string][] = [['brush', <IconBrush size={16} />, 'ag.paint_brush'], ['damage', <IconRubberStamp size={16} />, 'web.tex_tool_damage'], ['part', <IconBucketDroplet size={16} />, 'ag.paint_part'],
    ['all', <IconStack2 size={16} />, 'ag.paint_all'], ['erase', <IconEraser size={16} />, 'ag.paint_erase']];
  const now = brush.on && brush.fill !== 'decal' ? brush.fill : null;
  const paints = now === 'brush' || now === 'part' || now === 'all';
  return (
    <section className="eqs-tex">
      <Text fw={600}>{t('web.tex_hand')}</Text>
      <div className="eqt-tools">{tools.map(([k, icon, key]) => (
        <UnstyledButton key={k} className={now === k ? 'on' : ''} aria-pressed={now === k} onClick={() => kit.setTool(now === k ? { on: false } : { on: true, fill: k })}>{icon}<span>{t(key)}</span></UnstyledButton>))}</div>
      <Text size="xs" c="dimmed">{t(now ? `ag.paint_${now}_note` : 'web.tex_hand_about')}</Text>
      {now === 'damage' && <Seg value={brush.dmg} set={(v) => kit.setTool({ dmg: v })} data={['claws', 'scratch', 'hole', 'dent'].map((k) => ({ value: k, label: t('ag.dmg_' + k) }))} />}
      {paints && <>
        <Seg value={brush.look} set={(v) => kit.setTool({ look: v })} data={LOOKS.map((k) => ({ value: k, label: t('ag.look_' + k) }))} />
        {brush.look === 'paint' && <ColorInput size="xs" format="hex" withEyeDropper={false} label={t('ag.paint_colour')} value={brush.c} onChange={(v) => { if (/^#[0-9a-f]{6}$/i.test(v)) kit.setTool({ c: v }); }} />}
      </>}
      {now && now !== 'part' && now !== 'all' && <Pull label={t('web.tex_size')} min={1} max={15} step={0.5} value={brush.r} show={(v) => v + ' %'} onChange={(v) => kit.setTool({ r: v })} />}
      {now === 'damage' && <Pull label={t('web.tex_angle')} min={0} max={175} step={5} value={brush.ang} show={deg} onChange={(v) => kit.setTool({ ang: v })} />}
      {(paints || now === 'damage') && <Pull label={t('ag.paint_opacity')} min={0.1} max={1} step={0.05} value={brush.a} show={pct} onChange={(v) => kit.setTool({ a: v })} />}
      {!!kit.one?.marks && <Button size="compact-xs" variant="default" style={{ alignSelf: 'flex-start' }} leftSection={<IconX size={13} />} onClick={() => kit.clean('marks')}>{t('web.tex_clean', kit.one.marks)}</Button>}
    </section>
  );
}

// ------------------------------------------------------------------ the marks laid by themselves
const MARK_ICON: Record<string, ReactNode> = { scratch: <IconSlashes size={18} />, dent: <IconCircleDashed size={18} />, soot: <IconFlame size={18} />, rust: <IconBlur size={18} />, blood: <IconDroplet size={18} />, mud: <IconMountain size={18} /> };
function Marks({ kit }: { kit: Kit }) {
  const { t } = useI18n();
  const idle = kit.phase === 'idle';
  const w: Wear = (kit.one ? kit.one.wear : kit.ui.wear) || { amount: 0.5, seed: 1 };
  const any = MARKS.some((k) => w[k]);
  return (
    <section className="eqs-mat">
      <Text fw={600}>{t('web.tex_wear')}</Text>
      <Text size="xs" c="dimmed">{t('web.tex_wear_about')}</Text>
      <div className="eqt-marks">{MARKS.map((k) => (
        <UnstyledButton key={k} className={k + (w[k] ? ' on' : '')} disabled={!idle} aria-pressed={!!w[k]} onClick={() => kit.setWear({ ...w, [k]: w[k] ? 0 : 1 })}>{MARK_ICON[k]}<span>{t('web.tex_' + k)}</span></UnstyledButton>))}</div>
      {any && <>
        <Pull label={t('web.tex_amount')} min={0} max={1} step={0.1} value={w.amount} show={pct} off={!idle} onChange={(v) => kit.setWear({ ...w, amount: v })} />
        <Group gap={6}><Button size="compact-xs" variant="default" disabled={!idle} leftSection={<IconArrowsShuffle size={13} />} onClick={() => kit.setWear({ ...w, seed: w.seed + 1 })}>{t('web.tex_reroll')}</Button>
          <Button size="compact-xs" variant="subtle" color="gray" disabled={!idle} onClick={() => kit.setWear({ amount: w.amount, seed: w.seed })}>{t('web.set_tex_off')}</Button></Group></>}
    </section>
  );
}

// ------------------------------------------------------------------ the emblem
const EMB_LOOKS = ['image', 'paint', 'gold', 'silver'];
function Emblems({ kit }: { kit: Kit }) {
  const { t } = useI18n();
  const idle = kit.phase === 'idle', { one, brush } = kit;
  const can = one ? one.places : kit.places, now = one ? one.emblem : kit.ui.emblem;
  const [mine, setMine] = useState<Emblem>(() => now || { name: '', look: 'image', c: '#c9a227', size: 1, places: [] });
  useEffect(() => { if (now) setMine(now); }, [now]);
  const load = useRef(kit.loadPictures);
  useEffect(() => { load.current(); }, []);
  const hand = !!(one && brush?.on && brush.fill === 'decal');
  const put = (p: Partial<Emblem>) => {
    const e = { ...mine, ...p };
    if (p.name && !hand && !e.places.some((k) => can.includes(k)) && can.length) e.places = [can[0]];
    setMine(e);
    if (hand) kit.setTool({ decal: e.name, look: e.look, c: e.c });
    else if (e.name && (now || p.name)) kit.setEmblem(e.places.some((k) => can.includes(k)) ? e : null);
  };
  const add = (f: File | null) => {
    if (!f) return;
    const im = new Image(), url = URL.createObjectURL(f);
    im.onload = async () => {   // (as the editor's own upload takes it: up to 1024, a PNG with its transparency)
      const k = Math.min(1, 1024 / Math.max(im.width, im.height)), c = document.createElement('canvas'); c.width = Math.round(im.width * k); c.height = Math.round(im.height * k);
      c.getContext('2d')!.drawImage(im, 0, 0, c.width, c.height); URL.revokeObjectURL(url); await kit.addPicture(f.name, c.toDataURL('image/png'));
    };
    im.src = url;
  };
  return (<>
    <section className="eqs-mat">
      <Text fw={600}>{t('web.tex_emblem')}</Text>
      <Text size="xs" c="dimmed">{t('web.tex_emblem_about')}</Text>
      <div className="eqt-pics">
        {kit.pictures.map((p) => <UnstyledButton key={p.name} disabled={!idle} title={p.label} aria-label={p.label} aria-pressed={mine.name === p.name} className={mine.name === p.name ? 'on' : ''} onClick={() => put({ name: p.name })}><img src={p.url} alt="" /></UnstyledButton>)}
        <FileButton accept="image/*" onChange={add}>{(p) => <UnstyledButton {...p} className="add" disabled={!idle} title={t('web.tex_own_picture')} aria-label={t('web.tex_own_picture')}><IconPhotoPlus size={20} /></UnstyledButton>}</FileButton>
      </div>
      {mine.name && <Text size="xs" c="dimmed">{kit.pictures.find((p) => p.name === mine.name)?.label || mine.name}</Text>}
      {mine.name && <>
        <Seg value={mine.look} set={(v) => put({ look: v })} data={EMB_LOOKS.map((k) => ({ value: k, label: t('ag.look_' + k) }))} />
        {mine.look === 'paint' && <ColorInput size="xs" format="hex" withEyeDropper={false} label={t('ag.paint_colour')} disabled={!idle} value={mine.c || ''} onChange={(v) => { if (/^#[0-9a-f]{6}$/i.test(v) && v !== mine.c) put({ c: v }); }} />}
        {!hand && <>
          {can.length > 1 && <div><Text size="xs" fw={500} mb={4}>{t('web.tex_where')}</Text>
            <div className="eqt-seg">{can.map((k) => { const on = !!now && now.places.includes(k); return <UnstyledButton key={k} disabled={!idle} className={on ? 'on' : ''} aria-pressed={on}
              onClick={() => { const l = now ? now.places : []; const e = { ...mine, places: on ? l.filter((x) => x !== k) : [...l, k] }; setMine(e); kit.setEmblem(e.places.length ? e : null); }}>{t('web.tex_at_' + k)}</UnstyledButton>; })}</div></div>}
          {now && <><Pull label={t('web.tex_size')} min={0.4} max={2} step={0.1} value={mine.size} show={pct} off={!idle} onChange={(v) => put({ size: v })} />
            <Button size="compact-xs" variant="subtle" color="gray" style={{ alignSelf: 'flex-start' }} disabled={!idle} onClick={() => kit.setEmblem(null)}>{t('web.set_tex_off')}</Button></>}
        </>}
      </>}
      {!can.length && <Text size="xs" c="dimmed">{t(one ? 'web.tex_no_place_one' : 'web.tex_no_place')}</Text>}
    </section>
    {one?.brush && brush && <section className="eqs-tex">
      <Checkbox size="sm" checked={hand} disabled={!mine.name} label={t('web.tex_stamp')} onChange={(e) => kit.setTool(e.currentTarget.checked ? { on: true, fill: 'decal', decal: mine.name, look: mine.look, c: mine.c } : { on: false })} />
      <Text size="xs" c="dimmed">{t(mine.name ? 'web.tex_stamp_about' : 'web.tex_stamp_first')}</Text>
      {hand && <>
        <Pull label={t('web.tex_size')} min={1} max={15} step={0.5} value={brush.r} show={(v) => v + ' %'} onChange={(v) => kit.setTool({ r: v })} />
        <Pull label={t('web.tex_angle')} min={0} max={175} step={5} value={brush.ang} show={deg} onChange={(v) => kit.setTool({ ang: v })} />
        <Group gap="md" align="flex-end"><TextInput size="xs" w={110} label={t('web.tex_number')} maxLength={6} value={brush.num} onChange={(e) => kit.setTool({ num: e.currentTarget.value.replace(/\D/g, '') })} />
          <Checkbox size="xs" mb={6} checked={brush.flip} label={t('ag.paint_flip')} onChange={(e) => kit.setTool({ flip: e.currentTarget.checked })} /></Group>
      </>}
      {!!one.emblems && <Button size="compact-xs" variant="default" style={{ alignSelf: 'flex-start' }} leftSection={<IconX size={13} />} onClick={() => kit.clean('emblems')}>{t('web.tex_clean_emblems', one.emblems)}</Button>}
    </section>}
  </>);
}

// ------------------------------------------------------------------ by an image model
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
function Drawn({ kit, look }: { kit: Kit; look: Look }) {
  const { t } = useI18n(), names = useSlots();
  const [way, setWay] = useState('draw');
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
  const idle = kit.phase === 'idle', alone = kit.one ? kit.items[kit.one.i] : null;
  const list = kit.items.filter((x) => x.on && (!alone || x === alone)), ready = list.length > 0 && list.every((x) => x.again && x.state === 'made') && !kit.one?.changed;
  return (
    <section className="eqs-mat">
      <Seg value={way} set={setWay} data={[{ value: 'draw', label: t('web.set_way_draw') }, { value: 'paint', label: t('web.set_way_paint') }]} />
      <Text size="xs" c="dimmed">{t(`web.set_way_${way}_about`)}</Text>
      {way === 'draw' && <LibChips kit={kit} look={look} />}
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
        ? <Button size="sm" variant="light" leftSection={<IconSparkles size={16} />} loading={kit.phase === 'texture'} disabled={!idle || !kinds.length} onClick={() => kit.texture({ kinds, want, model, refs: refs.map((r) => r.path) })}>{t('web.set_draw_go')}</Button>
        : <><Button size="sm" variant="light" leftSection={<IconSparkles size={16} />} loading={kit.phase === 'paint'} disabled={!idle || !ready} onClick={() => kit.paint({ want, model })}>{t('web.set_paint_go', list.length)}</Button>
          {!ready && <Text size="xs" c="dimmed">{t(list.some((x) => !x.again) ? 'web.set_paint_first' : 'web.tex_apply_first')}</Text>}</>}
    </section>
  );
}

// ------------------------------------------------------------------ the right side
type Tab = 'look' | 'marks' | 'emblem' | 'ai';
export function TexPanel({ kit, toFitting, full }: { kit: Kit; toFitting: () => void; full: () => void }) {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>('look');
  useEffect(() => { if (kit.phase === 'idle') void kit.lone(); }, [kit.phase, kit.opened, kit.items.length]);
  const now = kit.opened ?? (kit.set ? { key: 'new', label: kit.sets.find((s) => s.set === kit.set)?.label || kit.set } : null);
  if (!now) return <aside className="panel eqs-panel"><Stack p="md" gap="xs"><Text fw={600}>{t('web.tex_pick_title')}</Text><Text size="sm" c="dimmed">{t('web.tex_pick_text')}</Text></Stack></aside>;
  const idle = kit.phase === 'idle', { one } = kit, x = one ? kit.items[one.i] : null;
  const shown = kit.items.map((q, i) => ({ q, i })).filter(({ q }) => q.on && q.item && q.state !== 'failed');
  const never = !kit.opened && shown.some(({ q }) => !q.again);   // (a set put on in the generation and not made yet: made whole)
  const n = never ? shown.length : shown.filter(({ q, i }) => q.state === 'new' || (one?.i === i && one.changed)).length;
  const look = one ? one.look : { ...mainLook(kit.items), ...kit.look };
  const what = kit.step.what ? t('ag.piece_' + kit.step.what) : '', at = Math.min(kit.step.done + 1, kit.step.total);
  const working = { idle: '', open: t('web.tex_opening', kit.step.done, kit.step.total), build: t(one || kit.step.total === 1 ? 'web.tex_building_one' : 'web.tex_building', at, kit.step.total, what), make: t('web.set_making', kit.step.done, kit.step.total),
    paint: t('web.set_painting', at, kit.step.total, kit.step.what), texture: t('web.set_drawing') }[kit.phase];
  const go = (v: Tab) => { if (kit.brush?.on) kit.setTool({ on: false }); setTab(v); };
  const tabs: [Tab, ReactNode][] = [['look', <IconPalette size={17} />], ['marks', <IconSlashes size={17} />], ['emblem', <IconShield size={17} />], ['ai', <IconSparkles size={17} />]];
  const noBrush = x ? !x.brush : !shown.some(({ q }) => q.brush);
  return (
    <aside className="panel eqs-panel">
      <div className="eqs-head">
        <Group justify="space-between" wrap="nowrap"><Text className="panel-title">{now.label}</Text>
          {n > 0 && !never && <Badge variant="light" color="ember" style={{ flex: 'none' }}>{t('web.tex_changed', n)}</Badge>}</Group>
        <div className="eqt-strip">
          {shown.length > 1 && <UnstyledButton className={'all' + (one ? '' : ' on')} disabled={!idle} aria-pressed={!one} onClick={() => kit.pick(null)}><IconStack2 size={20} /><span>{t('web.tex_all')}</span></UnstyledButton>}
          {shown.map(({ q, i }) => { const kind = t('ag.piece_' + q.piece); return (
            <Tooltip key={i} label={kind} openDelay={250}><UnstyledButton className={one?.i === i ? 'on' : ''} disabled={!idle} aria-label={kind} aria-pressed={one?.i === i} onClick={() => kit.pick(one?.i === i && shown.length > 1 ? null : i)}>
              {q.thumb ? <img src={q.thumb} alt="" /> : <PieceIcon piece={q.piece} style={q.style} size={34} />}
              {q.state === 'making' ? <i><Loader size={10} color="white" /></i> : !never && (q.state === 'new' || (one?.i === i && one.changed)) ? <i className="new" title={t('web.tex_not_applied')} /> : null}</UnstyledButton></Tooltip>); })}
        </div>
        <Group justify="space-between" wrap="nowrap" gap={8}>
          <Text size="xs" c="dimmed" lineClamp={2}>{x ? <><b>{t('ag.piece_' + x.piece)}</b>{x.of?.length ? ': ' + x.of.map((m) => m.label).join(', ') : ''}</> : t('web.tex_all_about')}</Text>
          {one && <Tooltip label={t('web.tex_full_about')} multiline w={260}><Button size="compact-xs" variant="subtle" color="gray" style={{ flex: 'none' }} leftSection={<IconTool size={14} />} disabled={!idle} onClick={() => { if (kit.brush?.on) kit.setTool({ on: false }); full(); }}>{t('web.tex_full')}</Button></Tooltip>}
        </Group>
        <SegmentedControl fullWidth size="sm" value={tab} onChange={(v) => go(v as Tab)} data={tabs.map(([k, icon]) => ({ value: k, label: <span className="eqt-tab">{icon}{t('web.tex_tab_' + k)}</span> }))} />
      </div>
      <ScrollArea className="eqs-scroll" type="auto">
        <Stack p="sm" pt={4} gap="md" key={one ? one.i : 'all'}>
          {(x ? x.drawn : shown.some(({ q }) => q.drawn)) && tab !== 'ai' && <Text size="xs" c="ember.3">{t(tab === 'look' ? 'web.tex_drawn_look' : 'web.tex_drawn')}</Text>}
          {tab === 'look' && <><MaterialPicker kit={kit} look={look} was={!never} reset={Object.keys(kit.look).length > 0 || (one ? one.changed : n > 0 && !never) ? () => kit.setLook(null) : null} /><Library kit={kit} look={look} /></>}
          {(tab === 'marks' || tab === 'emblem') && noBrush ? <Text size="sm" c="dimmed">{t('web.tex_no_brush')}</Text> : <>
            {tab === 'marks' && <><Marks kit={kit} />{one?.brush && kit.brush ? <HandMarks kit={kit} brush={kit.brush} /> : <Text size="xs" c="dimmed">{t('web.tex_hand_pick')}</Text>}</>}
            {tab === 'emblem' && <><Emblems kit={kit} />{!one && <Text size="xs" c="dimmed">{t('web.tex_stamp_pick')}</Text>}</>}
          </>}
          {tab === 'ai' && <Drawn kit={kit} look={look} />}
        </Stack>
      </ScrollArea>
      <div className="eqs-foot">
        {!idle && <Group gap={8} wrap="nowrap"><div style={{ flex: 1, minWidth: 0 }}><Text size="xs" role="status">{working}</Text>
          <Progress size="sm" mt={4} value={kit.step.total > 1 && kit.phase !== 'texture' ? Math.min(100, (100 * (kit.step.done + 0.3)) / kit.step.total) : 100} animated striped={kit.step.total <= 1 || kit.phase === 'texture'} /></div>
          {(kit.phase === 'make' || kit.phase === 'paint') && <Tooltip label={t('web.set_stop')}><ActionIcon variant="light" color="gray" aria-label={t('web.set_stop')} onClick={kit.stop}><IconPlayerStop size={16} /></ActionIcon></Tooltip>}</Group>}
        {idle && !n && kit.done.length > 0 && <Group gap={8} justify="space-between" wrap="nowrap"><Text size="xs" c="patina.3">{t('web.tex_applied', kit.done.length)}</Text>
          <Button size="compact-sm" variant="light" leftSection={<IconHanger size={14} />} onClick={toFitting}>{t('web.set_to_fitting')}</Button></Group>}
        <Button fullWidth size="md" leftSection={never ? <IconHammer size={18} /> : <IconCheck size={18} />} disabled={!idle || !n} onClick={async () => { if (!never) { void kit.apply(); return; } if (one) await kit.back(); void kit.make(false); }}>{never ? t('web.set_make', n) : n ? t('web.tex_apply', n) : t('web.tex_apply_none')}</Button>
        <Text size="xs" c="dimmed">{t(never ? 'web.tex_make_about' : 'web.tex_apply_about')}</Text>
      </div>
    </aside>
  );
}

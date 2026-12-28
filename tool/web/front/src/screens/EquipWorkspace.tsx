// Equipment: a finished piece | the procedural catalogue and its Workshop (shape, fit, materials: one step since
// 2026-12-11) | armour off a model → Check → Fitting room → Release, and Character → Looks. One procedural editor
// (tool/armour_gen_editor.html) stays loaded under all of them, on the current character: the Workshop and Looks show it
// with their part of its rail, Check shows its stage beside the shell's report, the catalogue's tiles, the Fitting room
// and Release cover it with pages of their own (EquipSteps). It talks to the shell by messages (adapters/armour_editor.js): the piece on and its
// catalogue come from it; the shell asks it to take a piece, to open one made before, to press its buttons. Its
// requests reach the server through the hidden field and button below (the editor's own way to talk to its page).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Group, SegmentedControl, Stack, Text, useMantineColorScheme } from '@mantine/core';
import { useLocalStorage } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import { IconArrowLeft, IconPhoto } from '@tabler/icons-react';
import EquipmentFinish from './EquipmentFinish';
import SavedScan from './SavedScan';
import ItemScan from './ItemScan';
import FitBar from './FitBar';
import { WearPanel, OutfitPanel } from './EquipTools';
import { CatalogPage, CheckPanel, FittingPage, ReleasePage, type CatBlock, type Made, type PieceOn } from './EquipSteps';
import { SetGallery, SetPanel } from './EquipSet';
import { TexGallery, TexPanel } from './EquipTexture';
import { useKit } from './useKit';
import { get, onTaskFinished } from '../api';
import { useI18n } from '../i18n';
import { asCharacter, useCurrent } from '../objects';
import LoadingVeil, { useFrameLoading } from '../components/LoadingVeil';
import type { Route, Step } from '../nav';
import { ZoomImage } from '../components/Zoom';

interface Shot { path: string; caption: string }
type Tab = 'shape' | 'fit' | 'materials';
const TABS: Tab[] = ['shape', 'fit', 'materials'];
// the three ways to a piece, each a step of its own in the menu (once one «Catalog» with a switch: hard to find):
// a finished GLB put on (WearPanel), a procedural piece from the catalogue, armour cut off a dressed model (OutfitPanel)
const PICK = ['ready', 'catalog', 'outfit', 'finish'];

//#GPT: keep requests and fitting selection scoped to the current rig.
//#GPT: Keep automatic motion checks alive across the ready and procedural tabs.
//#GPT: keep the current editor alive behind the finishing step, even without a rig.
export default function EquipWorkspace({ step, info, bridge, wear, go }:
  { step: string; info?: Step; bridge: [string, string]; wear: string[]; go: (r: Route) => void }) {
  const { t, lang } = useI18n();
  const { colorScheme } = useMantineColorScheme();
  const cur = useCurrent();
  const frame = useRef<HTMLIFrameElement>(null);
  const [tab, setTab] = useLocalStorage<Tab>({ key: 'sf3d.eq_tab', defaultValue: 'shape' });
  const [catalog, setCatalog] = useLocalStorage<CatBlock[]>({ key: 'sf3d.eq_catalog', defaultValue: [] });
  const [piece, setPiece] = useState<PieceOn | null>(null);
  const [refit, setRefit] = useState<{ rig: string; item: string; revision: number } | null>(null);
  useEffect(() => { if (step !== 'ready') setRefit(null); }, [step]);
  const [made, setMade] = useState<Made | null>(null);
  const [shots, setShots] = useState<Shot[]>([]);
  const [showShots, setShowShots] = useState(false);
  const rigged = asCharacter(cur) ? cur.rigged : null;
  // «Процедурная генерация брони» is one step with the Workshop (the user saw them as one thing, 2026-12-11): its tiles
  // while no piece is open, the editor (shape, fit, materials) once one is - picked, opened from a list, or still open
  // from before; «Сменить вещь» shows the tiles again (browse) without closing it
  // Since 2026-12-27 it opens on the whole set («Комплект», EquipSet); a piece alone is its second page. view: which of
  // the two, or the editor; from: where the editor was opened from, and «back» leads
  const [view, setView] = useState<'set' | 'piece' | 'edit'>('set');
  const [from, setFrom] = useState<'set' | 'piece'>('piece');
  const editing = step === 'catalog' && view === 'edit';
  // «Текстура брони» is the next step over the same editor; full: a piece of it in the editor's own rail of materials
  const [full, setFull] = useState(false);
  const texturing = step === 'texture', rail = editing || (texturing && full);
  const setBrowse = (on: boolean) => setView(on ? 'piece' : 'edit');
  // (what the editor shows: under the three ways to a piece, its catalogue)
  // (the Fitting room covers it as Release does: its rail as there)
  const editorStep = editing ? (TABS.includes(tab) ? tab : 'shape') : texturing ? (full ? 'materials' : 'texture') : PICK.includes(step) ? 'catalog' : step === 'fitting' ? 'release' : step;
  const stepNow = useRef(editorStep);
  stepNow.current = editorStep;
  // a new page only for another character, theme or language (the step it opens on is the one shown then)
  const src = useMemo(() => (rigged ? `/editor/equip?rigged=${encodeURIComponent(rigged)}&step=${stepNow.current}&theme=${colorScheme}&lang=${lang}` : null),
    [rigged, colorScheme, lang]);
  const loading = useFrameLoading(frame, src);
  const toEditor = (msg: object) => frame.current?.contentWindow?.postMessage(msg, location.origin);
  const kitPost = useCallback((msg: object) => { const f = frame.current?.contentWindow; if (!f) return false; f.postMessage(msg, location.origin); return true; }, []);
  // (a set made: what he wears in the fitting room is this set, with his hair and the clothes under it; pieces only
  // textured are not put on him by that, «To the fitting room» does)
  const kitMade = (items: string[], whole: boolean) => { loadMade(); if (whole) wearOnly(items); };
  const wearOnly = (items: string[]) => {
    if (!rigged) return;
    const key = 'sf3d.outfit.' + rigged, off: Record<string, boolean> = {};
    for (const r of made?.rows ?? []) if (!items.includes(r.item) && (r.set || !['undercloth', 'trousers', 'brayette'].includes(r.piece || ''))) off[r.item] = true;
    try { localStorage.setItem(key, JSON.stringify(off)); } catch { /* session only */ }
  };
  const kit = useKit(kitPost, src, kitMade);

  // the texture step: nothing open in the generation's editor under it; left, the piece taken alone goes back to the others
  useEffect(() => {
    if (step === 'texture') { if (view === 'edit' && from === 'set' && kit.set) void kit.back(); setView('set'); return; }
    setFull(false);
    if (kit.one) void kit.back();
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!kit.one) setFull(false); }, [kit.one]);
  const kitHeard = useRef(kit.heard);
  kitHeard.current = kit.heard;
  useEffect(() => { toEditor({ type: 'sf3d-step', step: editorStep }); }, [editorStep]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const on = (e: MessageEvent) => {
      if (e.origin !== location.origin || e.source !== frame.current?.contentWindow) return;
      if (String(e.data?.type || '').startsWith('sf3d-kit')) kitHeard.current(e.data);
      else if (e.data?.type === 'sf3d-piece') setPiece(e.data);
      else if (e.data?.type === 'sf3d-catalog' && Array.isArray(e.data.blocks) && e.data.blocks.length) setCatalog(e.data.blocks);
    };
    window.addEventListener('message', on);
    return () => window.removeEventListener('message', on);
  }, [setCatalog]);
  useEffect(() => { setPiece(null); }, [rigged]);
  // (the hair and beards too, for the Fitting room: Release lists the armour alone)
  const [hairMade, setHairMade] = useState<Made | null>(null);
  const generation = useRef(0);
  const [loadError, setLoadError] = useState('');
  const loadMade = () => {
    const current = ++generation.current;
    setLoadError('');
    if (!rigged) return;
    const url = '/api/equip/made?rigged=' + encodeURIComponent(rigged);
    Promise.all([get<Made>(url), get<Made>(url + '&hair=1')]).then(([clothes, hair]) => {
      if (current === generation.current) { setMade(clothes); setHairMade(hair); }
    }).catch(e => { if (current === generation.current) setLoadError(String(e)); });
  };
  useEffect(() => { setMade(null); setHairMade(null); setView('set'); loadMade(); }, [rigged]); // eslint-disable-line react-hooks/exhaustive-deps
  const goStep = (s: string) => go({ section: 'equipment', step: s });
  //#GPT: Both creation paths lead to one refit target, scoped to this character.
  const fit = (item: string) => {
    if (!rigged) return;
    setRefit(prev => ({ rig: rigged, item, revision: (prev?.revision ?? 0) + 1 }));
    goStep('ready');
  };
  useEffect(() => onTaskFinished((tk) => {
    if (tk.kind === 'char' && tk.meta?.what === 'wear') { loadMade(); return; }
    if (tk.meta?.rigged && tk.meta.rigged !== rigged) return;
    if (tk.kind !== 'equip' || tk.meta?.finish) return;
    loadMade();
    if (tk.result?.shots?.length && tk.meta?.action !== 'qa') { setShots(tk.result.shots); setShowShots(true); }
    //#GPT: Drop earlier bake previews when the corrected GLB is the only current view.
    else if (tk.meta?.action === 'generate') { setShots([]); setShowShots(false); }
    if (tk.status === 'error') notifications.show({ color: 'rust', title: tk.title, message: tk.error || '' });
    else if (tk.status === 'done' && tk.meta?.action === 'generate')   // the bake made: the check is next
      notifications.show({ color: 'patina', title: tk.title, message: (
        <Group gap="xs" justify="space-between"><Text size="sm">{t('web.eq_baked_next')}</Text>
          {tk.meta?.item && <Button size="compact-xs" onClick={() => fit(tk.meta.item)}>{t('web.eq_refit')}</Button>}
          <Button size="compact-xs" onClick={() => goStep('check')}>{t('web.eq_to_check')}</Button></Group>) });
  }), [rigged, lang]); // eslint-disable-line react-hooks/exhaustive-deps

  // (a tile or a piece made: the editor in this step; from Release, Check or the Fitting room too)
  // (a piece alone: a set on him not made yet is taken off first)
  const alone = () => { if (kit.set || kit.opened) void kit.close(); setFrom('piece'); setView('edit'); if (step !== 'catalog') goStep('catalog'); };
  const pick = (p: string, style: string | null) => { alone(); toEditor({ type: 'sf3d-pick', piece: p, style }); };
  const open = (item: string) => { alone(); toEditor({ type: 'sf3d-open', item }); };
  const editOne = async (i: number) => { if (await kit.edit(i)) { setFrom('set'); setView('edit'); } };
  const leave = () => { setView(from); if (from === 'set' && kit.set) void kit.back(); };
  const check = (item: string) => { toEditor({ type: 'sf3d-open', item }); goStep('check'); };
  const press = (id: string) => toEditor({ type: 'sf3d-click', id });

  const send = async () => {   // the editor wrote its request into the field and «clicked» the button
    const ta = document.querySelector<HTMLTextAreaElement>(`#${bridge[0]} textarea`);
    if (!ta || !ta.value) return;
    try {
      const r = await fetch('/api/equip/action', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: ta.value });
      const js = await r.json();
      if (!r.ok) throw new Error(js.detail || r.statusText);
      if (js.shots?.length) { setShots(js.shots); setShowShots(true); }
    } catch (e) {
      notifications.show({ color: 'rust', message: String(e) });
    }
  };

  const scanRows = [...(made?.rows ?? []), ...(hairMade?.rows ?? [])];
  const pieceName = <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>{t('web.piece')}: <Text span c={piece?.label ? undefined : 'dimmed'} fw={600}>{piece?.label || t('web.no_piece')}</Text></Text>;
  const about = rail ? t(`web.eq_tab_${editorStep}_about`) : step === 'catalog' ? t(view === 'set' ? 'web.set_about' : 'web.set_about_piece') : info ? t(info.about) : '';
  const kitOn = ((step === 'catalog' && view === 'set') || (texturing && !full)) && !!rigged;
  const cover = (PICK.includes(step) && !editing && !kitOn) || step === 'release' || step === 'fitting';
  const madeSets = useMemo(() => new Set((made?.rows ?? []).map((r) => r.set || '').filter(Boolean)), [made]);
  return (
    <div className="equip">
      {rigged && <SavedScan key={rigged} rigged={rigged} rows={scanRows} reload={loadMade} />}
      <Group className="equip-head" gap="md" wrap="nowrap">
        {step === 'catalog' && !editing && <SegmentedControl size="xs" value={view} onChange={(v) => setView(v as 'set' | 'piece')} style={{ flex: 'none' }}
          data={[{ value: 'set', label: t('web.set_tab') }, { value: 'piece', label: t('web.set_tab_piece') }]} />}
        {editing && <Button size="compact-sm" variant="light" style={{ flex: 'none' }} leftSection={<IconArrowLeft size={14} />} onClick={leave}>{t(from === 'set' ? 'web.set_back' : 'web.set_back_pieces')}</Button>}
        {texturing && full && <Button size="compact-sm" variant="light" style={{ flex: 'none' }} leftSection={<IconArrowLeft size={14} />} onClick={() => setFull(false)}>{t('web.tex_back')}</Button>}
        {(rail || (!PICK.includes(step) && !texturing)) && step !== 'release' && step !== 'fitting' && pieceName}
        {editing && <SegmentedControl size="xs" value={editorStep} onChange={(v) => setTab(v as Tab)}
          data={TABS.map((k) => ({ value: k, label: t(`web.eq_tab_${k}`) }))} />}
        {step === 'ready' && rigged ?
          <FitBar key={rigged} reload={loadMade} scanRows={scanRows} rows={made?.rows ?? []} rigged={rigged} select={fit} generate={open} room={() => goStep('fitting')} />
          : <Text size="xs" c="dimmed" truncate style={{ flex: 1 }}>{about}</Text>}
        {editing && piece && rigged && made?.rows.some(r => r.item === piece.item && r.editable && r.piece === piece.piece) &&
          <ItemScan key={rigged + ':' + piece.item} rigged={rigged} item={piece.item} rows={scanRows} reload={loadMade} />}
        {editing && piece && made?.rows.some(r => r.item === piece.item && r.editable && r.canFit) &&
          <Button size="compact-sm" onClick={() => fit(piece.item)}>{t('web.fit_saved')}</Button>}
        {(editing || step === 'look') && shots.length > 0 && <Button size="compact-sm" variant={showShots ? 'light' : 'subtle'} color="gray"
          leftSection={<IconPhoto size={14} />} onClick={() => setShowShots(!showShots)}>{t('web.shots', shots.length)}</Button>}
      </Group>
      {(editing || step === 'look') && showShots && shots.length > 0 && (
        <div className="shots">{shots.map((s) => (
          <ZoomImage key={s.path} src={s.path} group={shots.map((x) => x.path)} captions={shots.map((x) => x.caption)} title={s.caption} h={150} w="auto" fit="contain" />))}
        </div>)}
      <div className={'eq-body' + (step === 'check' ? ' check' : kitOn ? ' kit' : '')}>
        {kitOn && (texturing ? <TexGallery key="textured" kit={kit} rows={made?.rows ?? []} toCatalog={() => goStep('catalog')} toFinish={() => goStep('finish')} /> : <SetGallery key="gallery" kit={kit} made={madeSets} />)}
        <div className="eq-editor" key="editor">
          {src ? <div className="frame-box">
            <iframe ref={frame} key={src} src={src} className="equip-frame" title={t('web.editor_title')} onLoad={() => toEditor({ type: 'sf3d-hello' })} />
            {loading && !cover && kit.phase === 'idle' && <LoadingVeil text={t('web.loading_model')} />}
          </div>
            : <div className="placeholder"><Text c="ember.3">{asCharacter(cur) ? t('web.need_rig', cur.name) : t('web.need_character')}</Text></div>}
        </div>
        {kitOn && !texturing && <SetPanel kit={kit} catalog={catalog} edit={editOne} toFitting={() => goStep('fitting')} toTexture={() => goStep('texture')} />}
        {kitOn && texturing && <TexPanel kit={kit} full={() => setFull(true)}
          toFitting={() => { const l = kit.items.filter((x) => x.on && x.again && x.item).map((x) => x.item!); if (l.length > 1) wearOnly(l); goStep('fitting'); }} />}
        {step === 'check' && rigged && <CheckPanel rigged={rigged} piece={piece} press={press} />}
        {(src || step === 'finish') && cover && (
          <div className="eq-cover">
            {step === 'ready' && <WearPanel key={refit?.revision} ids={wear} item={refit && refit.rig === rigged ? refit.item : undefined} />}
            {step === 'finish' && <EquipmentFinish scope={rigged ?? 'none'} key={rigged ?? 'none'} rows={made?.rows ?? []} onReplaced={loadMade} />}
            {step === 'outfit' && <OutfitPanel />}
            {step === 'catalog' && <CatalogPage catalog={catalog} made={made} current={piece} pick={pick} open={open} fit={fit} back={() => { setFrom('piece'); setView('edit'); }} />}
            {step === 'release' && <ReleasePage rigged={rigged} made={made} reload={loadMade} open={open} fit={fit} check={check} press={press} toCatalog={() => { setBrowse(true); goStep('catalog'); }} />}
            {step === 'fitting' && rigged && (loadError ? <Stack p="md"><Text c="rust">{loadError}</Text><Button onClick={loadMade}>{t('web.eq_retry')}</Button></Stack>
              : <FittingPage key={rigged} reload={loadMade} rigged={rigged} made={made} hair={hairMade} open={open} fit={fit} />)}
          </div>)}
      </div>
      <div id={bridge[0]} hidden><textarea defaultValue="" /></div>
      <button id={bridge[1]} type="button" hidden onClick={send} />
    </div>
  );
}

// The equipment's steps around the procedural editor (EquipWorkspace keeps the editor; these are the shell's own parts):
// Catalog (what to make, the pieces made - its tiles while no piece is open there), Check's panel (the bake, the
// check in motion over the clips, the Godot fitting room), the Fitting room (the character in all its pieces) and
// Release (the character's pieces in a table).
import { useEffect, useState } from 'react';
import { Alert, Badge, Button, Checkbox, Group, Progress, ScrollArea, Slider, Stack, Table, Text, Title, UnstyledButton } from '@mantine/core';
import { IconFolder, IconRefresh } from '@tabler/icons-react';
import { fileUrl, get, live, post, useStore, type TaskSummary } from '../api';
import { useI18n } from '../i18n';
import { latest, useFitJobs, validFit } from './fitJobs';
import LayerScan from './LayerScan';
import PieceIcon from '../components/PieceIcon';
import { StylePic } from './EquipTexture';
import LoadingVeil from '../components/LoadingVeil';
import { ZoomImage } from '../components/Zoom';
import Viewer3D from '../components/Viewer3D';
import ZoneEditor from './ZoneEditor';

export interface PieceOn { piece: string | null; style: string | null; label: string; item: string }
export interface CatBlock { title: string; hair: boolean; items: { piece: string; style: string | null; label: string }[] }
export interface MadeRow {
  item: string; piece: string | null; label: string; style: string | null; set?: string | null; layer: number | null; glb: string; when: number;
  editable: boolean; canFit?: boolean; openShoe?: boolean; qa: { bad: boolean; stale: boolean; when: number } | null;
}
export interface Made { rows: MadeRow[]; folder: string }
interface QaRow { clip: string; through: number | null; edgeFrame?: number | null; holeFrame?: number | null; holes: number | null; edge: number | null; frame: number | null; facing?: string; held?: boolean; bad: boolean }
interface QaReport { item: string; made: boolean; baked?: number | null; checked: boolean; when?: number; rows?: QaRow[]; bad?: boolean; stale?: boolean; shots?: { path: string; caption: string }[] }

const pct = (x: number | null | undefined) => (x == null ? '—' : `${(x * 100).toFixed(1).replace('.', ',')} %`);

export function QaBadge({ qa }: { qa: MadeRow['qa'] }) {
  const { t } = useI18n();
  if (!qa) return <Badge variant="light" color="gray">{t('web.eq_qa_never')}</Badge>;
  if (qa.stale) return <Badge variant="light" color="yellow">{t('web.eq_qa_old')}</Badge>;
  return qa.bad ? <Badge variant="light" color="ember">{t('web.eq_qa_warn')}</Badge> : <Badge variant="light" color="patina">{t('web.eq_qa_ok')}</Badge>;
}

// ------------------------------------------------------------------ Catalog: what to make, the pieces made
// (one step with the Workshop since 2026-12-11: a tile or a piece made opens the editor - shape, fit, materials - in
// this same step; «back» returns to the piece open there)
export function CatalogPage({ catalog, made, current, pick, open, fit, back }:
  { catalog: CatBlock[]; made: Made | null; current: PieceOn | null; pick: (piece: string, style: string | null) => void; open: (item: string) => void;
    fit: (item: string) => void; back?: () => void }) {
  const { t } = useI18n();
  const mine = (made?.rows ?? []).filter((r) => r.editable);
  return (
    <ScrollArea h="100%">
      <Stack p="md" gap="lg" maw={1400}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Text size="sm" c="dimmed">{t('web.eq_pick_text')}</Text>
          {back && current?.piece && <Button size="xs" variant="light" onClick={back} style={{ flex: 'none' }}>{t('web.eq_back_to_piece', current.label || current.item)}</Button>}
        </Group>
        {mine.length > 0 && (
          <Stack gap={6}>
            <Text fw={600}>{t('web.eq_made')}</Text>
            <Group gap={6}>
              {mine.map((r) => (
                <Button.Group key={r.item}>
                  <Button size="compact-sm" variant="default" leftSection={<PieceIcon piece={r.piece} style={r.style} size={20} />} onClick={() => open(r.item)}
                    title={t('web.fit_parameters')}>{r.item}</Button>
                  {r.canFit && <Button size="compact-sm" variant="light" onClick={() => fit(r.item)}>{t('web.eq_refit')}</Button>}
                </Button.Group>))}
            </Group>
          </Stack>)}
        {catalog.filter((b) => !b.hair && b.items.length).map((b) => (
          <Stack key={b.title} gap={6}>
            <Text fw={600}>{b.title}</Text>
            <div className="piece-tiles">
              {b.items.map((it) => {
                const on = current?.piece === it.piece && (current?.style || null) === (it.style || null);
                return (
                  <UnstyledButton key={it.piece + (it.style || '')} className={'piece-tile' + (on ? ' on' : '')} onClick={() => pick(it.piece, it.style)}>
                    <StylePic piece={it.piece} style={it.style} size={72} />
                    <span>{it.label}</span>
                  </UnstyledButton>);
              })}
            </div>
          </Stack>))}
      </Stack>
      {!catalog.length && <LoadingVeil text={t('web.eq_catalog_loading')} />}
    </ScrollArea>
  );
}

// ------------------------------------------------------------------ Fitting room: the character in everything it has
// (the user, 2026-12-11: «посмотреть на модели всю броню которая у него есть в папке с моделью … и так же посмотреть в
// годот … он как то размазан по всему приложению»). Every piece fitted to the character (its folder: procedural, a
// finished GLB, cut by the knife; hair and beards too) on the rigged character in one view, each shown or hidden; the
// same set in the Godot fitting room - the editor's own «room» button (Check and Release press it too).
//#GPT: persist selection per rig and bypass the hidden editor draft.
//#GPT: enable painting for imported or generated items, including open footwear.
export function FittingPage({ rigged, made, hair, open, fit, reload }:
  { rigged: string; made: Made | null; hair: Made | null; reload: () => void; fit: (item: string) => void; open: (item: string) => void }) {
  const { t } = useI18n();
  const rows = [...(made?.rows ?? []), ...(hair?.rows ?? [])];
  const storage = 'sf3d.outfit.' + rigged;
  const [paint,setPaint] = useState<MadeRow|null>(null);
  const [strapStrength, setStrapStrength] = useState(100);
  const [off, setOff] = useState<Record<string, boolean>>(() => {
    try { return JSON.parse(localStorage.getItem(storage) || '{}') || {}; } catch { return {}; }
  });
  const [opening, setOpening] = useState(false);
  const [message, setMessage] = useState('');
  useEffect(() => { try { localStorage.setItem(storage, JSON.stringify(off)); } catch { /* session only */ } }, [off, storage]);
  const selected = rows.filter(r => !off[r.item]).map(r => r.item);
  const { motion, scan, pack, skin, mending, exporting, scanning, pending } = useFitJobs(rigged);
  const valid = validFit(rows.filter(r => !off[r.item]));
  //#GPT: Export the current checked pieces and the same motion strength as the fitting room.
  const room = async (fit = false, packProject = false) => {
    setOpening(true); setMessage('');
    try {
      const r = await post<{ log?: string }>('/api/equip/action', { action: packProject ? 'outfit_export' : fit ? 'motion_fit' : 'wardrobe', rigged, selected, strap_strength: strapStrength, id: Date.now() });
      setMessage(r.log || '');
    } catch (e) { setMessage(String(e)); } finally { setOpening(false); }
  };
  const mend = () => { setMessage(''); post('/api/equip/action', { action: 'skin_fix', rigged, selected, id: Date.now() }).catch(e => setMessage(String(e))); };
  const extras = rows.filter((r) => r.glb).map((r) => ({ url: fileUrl(r.glb, r.when), visible: !off[r.item] }));
  const all = rows.length > 0 && rows.every((r) => !off[r.item]);
  // the sets he has pieces of: one click leaves that set on him, with what goes under it and his hair
  const sets = [...new Set(rows.map((r) => r.set || '').filter(Boolean))];
  const under = (r: MadeRow) => !r.set && ['undercloth', 'trousers', 'brayette', 'hair', 'beard', 'brows', 'lashes'].includes(r.piece || '');   // (another set's own leggings go with it)
  const inSet = (r: MadeRow, s: string) => r.set === s || (under(r) && !rows.some((q) => q.set === s && q.piece === r.piece) && !off[r.item]);
  const worn = sets.find((s) => rows.every((r) => !off[r.item] === inSet(r, s)));
  return (
    <div className="fitting">
      {paint && <ZoneEditor rigged={rigged} row={paint} close={()=>setPaint(null)} />}
      <div className="fitting-view">
        <Viewer3D url={fileUrl(rigged)} extras={extras} empty={t('web.need_character')} />
      </div>
      <ScrollArea className="fitting-list">
        <Stack p="sm" gap="xs">
          <Title order={5}>{t('web.eq_fit_title', selected.length)}</Title>
          <Text size="xs" c="dimmed">{t('web.eq_fit_note')}</Text>
          {message && <Text size="xs" role="status">{message}</Text>}
          <Group gap={6}>
            <Button size="xs" variant="default" loading={opening} disabled={!made || !hair || !rows.length} onClick={() => room()}>{t('ed.fitting_room_in_godot')}</Button>
            {made?.folder && <Button size="xs" variant="subtle" color="gray" leftSection={<IconFolder size={14} />}
              onClick={() => post('/api/open', { path: made.folder })}>{t('web.eq_rel_folder')}</Button>}
          </Group>
          {rows.some(r => !off[r.item] && ['cuirass','pauldron','footwear'].includes(r.piece || '')) && (
            <Stack gap={4}>
              <Text size="xs">{t('web.strap_fit')} · {strapStrength}%</Text>
              <Slider value={strapStrength} onChange={setStrapStrength} step={5} disabled={pending || scanning || exporting}
                thumbLabel={t('web.strap_fit')} label={v => v + '%'} />
              <Text size="xs" c="dimmed">{t('web.strap_hint')}</Text>
            </Stack>
          )}
          <LayerScan rigged={rigged} rows={rows} reload={reload} selected={selected} strength={strapStrength} task={scan}
            disabled={!made || !hair || opening || pending || exporting} valid={valid} />
          <Button size="xs" variant="subtle" disabled={!made || !hair || !valid || opening || scanning || exporting} loading={pending}
            onClick={() => room(true)}>{t('web.motion_fit')}</Button>
          <Text size="xs" c="dimmed">{t(pending ? 'web.motion_running' : valid ? 'web.motion_tip' : 'web.motion_empty')}</Text>
          {motion?.status === 'done' && <Text size="xs">{motion.result?.log}</Text>}
          <Button size="xs" variant="light" loading={mending} disabled={!made || !selected.length || opening || pending || scanning || exporting} onClick={mend}>{t('web.skin_fix')}</Button>
          <Text size="xs" c="dimmed">{t(mending ? 'web.skin_running' : 'web.skin_hint')}</Text>
          {skin?.status === 'done' && <Text size="xs" style={{ whiteSpace: 'pre-line' }}>{skin.result?.log}</Text>}
          {skin?.status === 'error' && <Text size="xs" c="rust">{skin.error}</Text>}
          {motion?.status === 'error' && <Text size="xs" c="rust">{motion.error}</Text>}
          <Button size="xs" variant="light" onClick={() => room(true, true)} loading={exporting}
            disabled={!made || !hair || opening || pending || scanning || !valid}>{t('web.pack_start')}</Button>
          <Text size="xs" c="dimmed">{t('web.pack_hint')}</Text>
          {pack?.status === 'error' && <Text size="xs" c="rust">{pack.error}</Text>}
          {pack?.status === 'done' && pack.result?.folder && <>
            <Text size="xs">{pack.result.log}</Text>
            <Button size="xs" variant="default" leftSection={<IconFolder size={14} />}
              onClick={() => post('/api/open', { path: pack.result.folder }).catch(e => setMessage(String(e)))}>
              {t('web.pack_open')}
            </Button>
          </>}
          {!made && <Text c="dimmed" size="sm">{t('web.eq_catalog_loading')}</Text>}
          {made && !rows.length && <Text size="sm">{t('web.eq_rel_empty')}</Text>}
          {sets.length > 0 && <Group gap={4}><Text size="xs" c="dimmed">{t('web.set_wear_set')}</Text>{sets.map((s) => (
            <Button key={s} size="compact-xs" variant={worn === s ? 'light' : 'default'} disabled={scanning}
              onClick={() => setOff(Object.fromEntries(rows.filter((r) => !inSet(r, s)).map((r) => [r.item, true])))}>{t('ag.style_' + s)}</Button>))}</Group>}
          {rows.length > 1 && <Checkbox size="xs" disabled={scanning} label={t('web.eq_fit_all')} checked={all} indeterminate={!all && rows.some((r) => !off[r.item])}
            onChange={() => setOff(all ? Object.fromEntries(rows.map((r) => [r.item, true])) : {})} />}
          {rows.map((r) => (
            <Group key={r.item} gap={4} wrap="nowrap" justify="space-between" className="fitting-row">
              <Checkbox size="xs" disabled={scanning} checked={!off[r.item]} onChange={(e) => { const v = e.currentTarget.checked; setOff((o) => ({ ...o, [r.item]: !v })); }}
                label={<Group gap={6} wrap="nowrap"><PieceIcon piece={r.piece} style={r.style} size={22} />
                  <span><Text size="sm" span fw={500}>{r.item}</Text> <Text size="xs" span c="dimmed">{r.label}{r.layer != null ? ` · ${t('web.eq_rel_layer')} ${r.layer}` : ''}</Text></span></Group>} />
              {['cuirass','pauldron','footwear'].includes(r.piece||'') &&
                <Button size="compact-xs" variant="light" onClick={()=>setPaint(r)}>{t('web.zones')}</Button>}
              {r.canFit && <Button size="compact-xs" variant="light" onClick={() => fit(r.item)}>{t('web.eq_refit')}</Button>}
              {r.editable && <Button size="compact-xs" variant="subtle" onClick={() => open(r.item)}>{t('web.fit_parameters')}</Button>}
            </Group>))}
        </Stack>
      </ScrollArea>
    </div>
  );
}

// ------------------------------------------------------------------ Check: the bake, the check in motion, Godot


//#GPT: discard late responses when switching pieces.
export function CheckPanel({ rigged, piece, press }: { rigged: string; piece: PieceOn | null; press: (id: string) => void }) {
  const { t, lang } = useI18n();
  const tasks = useStore(live, (s) => s.tasks);
  const finished = useStore(live, (s) => s.finished);
  const item = piece?.item || '';
  const [rep, setRep] = useState<QaReport | null>(null);
  useEffect(() => {
    setRep(null);
    if (!item) return;
    let active = true;
    get<QaReport>(`/api/equip/qa?rigged=${encodeURIComponent(rigged)}&item=${encodeURIComponent(item)}`).then(r => { if (active) setRep(r); }).catch(() => { if (active) setRep(null); });
    return () => { active = false; };
  }, [rigged, item, finished]);
  const bake = latest(tasks, rigged, item, 'generate'), qa = latest(tasks, rigged, item, 'qa');
  const fix = latest(tasks, rigged, item, 'fix');
  const running = (x?: TaskSummary) => !!x && (x.status === 'running' || x.status === 'queued');
  const when = (s?: number) => (s ? new Date(s * 1000).toLocaleString(lang) : '');
  if (!piece?.piece) return <div className="panel"><Stack p="sm"><Text c="dimmed">{t('web.eq_pick_title')}</Text></Stack></div>;
  const made = !!rep?.made;
  return (
    <ScrollArea className="panel">
      <Stack p="sm" gap="md">
        <div><div className="panel-title">{piece.label}</div><div className="field-note">{item}</div></div>

        <Stack gap={6}>
          <Text fw={600}>{t('web.eq_bake')}</Text>
          {running(bake) ? <><Text size="sm">{t('web.eq_bake_running')}</Text><Progress value={(bake!.progress ?? 0) * 100} animated striped /></>
            : bake?.status === 'error' ? <Text size="sm" c="rust.4">{t('web.eq_bake_failed', bake.error || '')}</Text>
            : made ? <Text size="sm" c="patina.4">{t('web.eq_bake_done', when(rep?.baked ?? undefined))}</Text>
            : <Text size="sm" c="dimmed">{t('web.eq_bake_none')}</Text>}
          <Group><Button size="xs" variant={made ? 'default' : 'filled'} disabled={running(bake)} onClick={() => press('go')}>{t(made ? 'web.eq_bake_again' : 'web.eq_bake_go')}</Button></Group>
        </Stack>

        <Stack gap={6}>
          <Text fw={600}>{t('web.eq_qa')}</Text>
          {!made && <Text size="sm" c="dimmed">{t('web.eq_need_bake')}</Text>}
          {made && running(qa) && <><Text size="sm">{t('web.eq_qa_running')}</Text><Progress value={100} animated striped /></>}
          {made && !running(qa) && !rep?.checked && <Text size="sm" c="dimmed">{t('web.eq_qa_none')}</Text>}
          {rep?.checked && rep.stale && <Alert color="yellow" p="xs">{t('web.eq_qa_stale')}</Alert>}
          {rep?.checked && !rep.stale && <Text size="sm" c={rep.bad ? 'ember.4' : 'patina.4'}>{t(rep.bad ? 'web.eq_qa_bad' : 'web.eq_qa_good')} {when(rep.when)}</Text>}
          <Group><Button size="xs" variant={made && (!rep?.checked || rep.stale) ? 'filled' : 'default'} disabled={!made || running(qa) || running(bake)}
            onClick={() => press('qa')}>{t('web.eq_qa_go')}</Button></Group>
          {rep?.checked && rep.rows && rep.rows.length > 0 && (
            <Table fz="xs" verticalSpacing={4} horizontalSpacing={6} className="qa-table">
              <Table.Thead><Table.Tr><Table.Th>{t('web.eq_qa_clip')}</Table.Th><Table.Th>{t('web.eq_qa_through')}</Table.Th>
                <Table.Th>{t('web.eq_qa_holes')}</Table.Th><Table.Th>{t('web.eq_qa_edge')}</Table.Th><Table.Th>{t('web.eq_qa_frame')}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>{rep.rows.map((r) => (
                <Table.Tr key={r.clip} className={r.bad ? 'bad' : undefined}>
                  <Table.Td>{r.clip}</Table.Td>
                  <Table.Td c={r.bad ? 'ember.4' : undefined}>{r.held ? String(r.through) : pct(r.through)}</Table.Td>
                  <Table.Td>{pct(r.holes)}{r.holeFrame != null && <small> · {t('web.eq_qa_frame')} {r.holeFrame}</small>}</Table.Td>
                  <Table.Td>{r.held ? (r.facing || '—') : pct(r.edge)}{r.edgeFrame != null && <small> · {t('web.eq_qa_frame')} {r.edgeFrame}</small>}</Table.Td><Table.Td>{r.frame ?? '—'}</Table.Td>
                </Table.Tr>))}
              </Table.Tbody>
            </Table>)}
          {rep?.shots && rep.shots.length > 0 && (
            <Stack gap={4}>
              <Text size="xs" c="dimmed">{t('web.eq_qa_shots')}</Text>
              <div className="qa-shots">{rep.shots.map((s) => (
                <ZoomImage key={s.path} src={s.path} url={fileUrl(s.path, rep.when)} group={(rep.shots || []).map((x) => x.path)} captions={(rep.shots || []).map((x) => x.caption)} title={s.caption} radius="sm" />))}</div>
            </Stack>)}
        </Stack>

        <Stack gap={6}>
          <Text fw={600}>{t('web.eq_fix')}</Text>
          <Text size="sm" c="dimmed">{t('web.eq_fix_note')}</Text>
          <Group><Button size="xs" variant="default" disabled={!made || running(fix) || running(bake) || running(qa)}
            onClick={() => press('fix')}>{t('web.eq_fix_go')}</Button></Group>
          {running(fix) && <Progress value={100} animated striped />}
          {fix?.status === 'error' && <Text size="sm" c="rust.4">{fix.error || ''}</Text>}
        </Stack>

        <Stack gap={6}>
          <Text fw={600}>{t('ed.fitting_room_in_godot')}</Text>
          <Text size="sm" c="dimmed">{t('web.eq_godot_note')}</Text>
          <Group><Button size="xs" variant="default" onClick={() => press('room')}>{t('web.eq_godot')}</Button></Group>
        </Stack>
      </Stack>
    </ScrollArea>
  );
}

// ------------------------------------------------------------------ Release: the character's pieces
//#GPT: Keep file diagnostics separate from the last animation report.
export function ReleasePage({ rigged, made, reload, open, fit, check, press, toCatalog }:
  { rigged: string | null; made: Made | null; reload: () => void; open: (item: string) => void; fit: (item: string) => void; check: (item: string) => void; press: (id: string) => void; toCatalog: () => void }) {
  const { t, lang } = useI18n();
  const rows = made?.rows ?? [];
  const [files, setFiles] = useState<Record<string, string[]> | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setFiles(null);
    setFailed(false);
    if (rigged && made?.rows.length) {
      get<Record<string, string[]>>('/api/equip/preflight?rigged=' + encodeURIComponent(rigged))
        .then(data => { if (active) setFiles(data); })
        .catch(() => { if (active) setFailed(true); });
    }
    return () => { active = false; };
  }, [rigged, made]);
  const warnings = rows.filter(r => files?.[r.item]?.length !== 0).length;
  const pending = rows.filter(r => !r.qa || r.qa.stale).length;
  const bad = rows.filter(r => r.qa?.bad && !r.qa.stale).length;
  return (
    <ScrollArea h="100%">
      <Stack p="md" gap="md" maw={1200}>
        <Group justify="space-between" wrap="wrap">
          <Title order={4}>{t('web.eq_rel_title', rows.length)}</Title>
          <Group gap="xs">
            <Button size="xs" variant="default" onClick={() => press('layersGo')} title={t('web.eq_layers_note')}>{t('ag.layers_rebuild')}</Button>
            <Button size="xs" variant="default" onClick={() => press('room')}>{t('ed.fitting_room_in_godot')}</Button>
            {made?.folder && <Button size="xs" variant="default" leftSection={<IconFolder size={14} />} onClick={() => post('/api/open', { path: made.folder })}>{t('web.eq_rel_folder')}</Button>}
            <Button size="xs" variant="subtle" color="gray" onClick={reload} aria-label={t('ui.refresh')}><IconRefresh size={14} /></Button>
          </Group>
        </Group>
        {!made && <Text c="dimmed">{t('web.eq_catalog_loading')}</Text>}
        {made && !rows.length && (
          <Stack gap="sm" align="flex-start"><Text>{t('web.eq_rel_empty')}</Text><Button onClick={toCatalog}>{t('web.eq_open_catalog')}</Button></Stack>)}
        {rows.length > 0 && <Alert color={failed || (files && warnings) || pending || bad ? 'yellow' : 'blue'}>
          <Text size="sm" fw={600}>{failed ? t('web.pre_failed') : files
            ? t('web.pre_summary', rows.length, warnings) : t('web.pre_running')}</Text>
          <Text size="sm">{t('web.pre_motion', pending, bad)}</Text>
        </Alert>}
        {rows.length > 0 && (
          <Table highlightOnHover verticalSpacing={6}>
            <Table.Thead><Table.Tr>
              <Table.Th>{t('web.eq_rel_piece')}</Table.Th><Table.Th>{t('web.eq_rel_kind')}</Table.Th><Table.Th>{t('web.eq_rel_layer')}</Table.Th>
              <Table.Th>{t('web.eq_rel_qa')}</Table.Th><Table.Th>{t('web.eq_rel_when')}</Table.Th><Table.Th />
            </Table.Tr></Table.Thead>
            <Table.Tbody>{rows.map((r) => (
              <Table.Tr key={r.item}>
                <Table.Td><Group gap={8} wrap="nowrap"><PieceIcon piece={r.piece} style={r.style} size={30} /><Text size="sm" fw={500}>{r.item}</Text></Group></Table.Td>
                <Table.Td><Text size="sm">{r.label || '—'}</Text>{!r.editable && <Text size="xs" c="dimmed">{t('web.eq_rel_fitted')}</Text>}</Table.Td>
                <Table.Td>{r.layer ?? '—'}</Table.Td>
                <Table.Td><QaBadge qa={r.qa} />
                  {files && (files[r.item] ?? ['unreadable']).map(code =>
                    <Text key={code} size="xs" c="yellow.5" maw={310}>{t('web.pre_' + code)}</Text>)}
                </Table.Td>
                <Table.Td><Text size="xs" c="dimmed">{r.when ? new Date(r.when * 1000).toLocaleString(lang) : ''}</Text></Table.Td>
                <Table.Td><Group gap={4} justify="flex-end" wrap="nowrap">
                  {r.canFit && <Button size="compact-xs" variant="light" onClick={() => fit(r.item)}>{t('web.eq_refit')}</Button>}
                  {r.editable && <Button size="compact-xs" variant="default" onClick={() => open(r.item)}>{t('web.fit_parameters')}</Button>}
                  {r.editable && <Button size="compact-xs" variant="subtle" onClick={() => check(r.item)}>{t('web.eq_rel_check')}</Button>}
                </Group></Table.Td>
              </Table.Tr>))}
            </Table.Tbody>
          </Table>)}
      </Stack>
    </ScrollArea>
  );
}

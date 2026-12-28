// A whole set of armour in the procedural editor, driven from the shell (tool/armour_set_maker.js through the adapter):
// a set is put on at once, its pieces are ticked, swapped, given one material and texture, then made in Blender in one
// go. The state stands here, above the screens, so it is still there after a piece was opened in the editor's own tabs.
// «Текстура брони» (EquipTexture.tsx, 2026-12-28) works on the same state: a set or a piece made before is opened in it
// (mode 'saved'), gets another material, marks, emblems, and only what changed is made again.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocalStorage } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';

export interface KitPiece { piece: string; style: string; label: string }
export interface KitSet { set: string; label: string; look: Look | null; pieces: KitPiece[] }
export interface LibMat { source: string; id: string; name: string; size_cm: number; color: string; thumb?: string }
export interface Look { material?: string; detail?: string; trim?: string; tint?: string; cloth?: string; wear?: number; glow?: string; libmat?: Record<string, LibMat>; made_mat?: string }
export interface Of { slot: string; label: string; color: string }
// 'new': not made yet, or changed since; 'made': as its file is
export type ItemState = 'new' | 'queued' | 'making' | 'made' | 'failed';
// again: there is a file of it already; drawn: an image model's texture on it; brush: paint and marks can go on it
export interface KitItem extends KitPiece { on: boolean; item?: string; thumb?: string; of?: Of[]; state: ItemState; error?: string; extra?: boolean; again?: boolean; look?: Look; drawn?: boolean; brush?: boolean }
export const MARKS = ['scratch', 'dent', 'soot', 'rust', 'blood', 'mud'] as const;
export type Wear = Partial<Record<(typeof MARKS)[number], number>> & { amount: number; seed: number };
export interface Emblem { name: string; look: string; c?: string; a?: number; size: number; places: string[] }
export interface Picture { name: string; label: string; own: boolean; url: string }
export interface Brush { on: boolean; fill: 'brush' | 'part' | 'all' | 'erase' | 'decal' | 'damage'; look: string; c: string; a: number; dmg: string; decal: string; num: string; flip: boolean; r: number; s: number; ang: number }
// the piece taken alone: what is on it now (marks, emblems: how many were put by hand)
export interface One { i: number; look: Look; marks: number; emblems: number; wear: Wear | null; emblem: Emblem | null; places: string[]; drawn: boolean; brush: boolean; changed: boolean }
export interface Metal { id: string; label: string; color: string; metal: boolean }
export type Phase = 'idle' | 'open' | 'build' | 'make' | 'paint' | 'texture';
interface Ui { wear?: Wear | null; emblem?: Emblem | null }
// how the set stands, as the editor tells it after every change
interface All { items: { i: number; item?: string; piece: string; again?: boolean; failed?: boolean; of?: Of[]; thumb?: string; on?: boolean; look?: Look; drawn?: boolean; brush?: boolean }[]; changed: number[]; ui: Ui; places: string[] }
interface Built extends All { ok: boolean; errs: { piece: string; log: string }[] }

export function useKit(post: (msg: object) => boolean, src: string | null, onMade: (items: string[], whole: boolean) => void) {
  const [sets, setSets] = useLocalStorage<KitSet[]>({ key: 'sf3d.eq_sets', defaultValue: [] });
  const [metals, setMetals] = useLocalStorage<Metal[]>({ key: 'sf3d.eq_metals', defaultValue: [] });
  const [styles, setStyles] = useLocalStorage<Record<string, { style: string; label: string }[]>>({ key: 'sf3d.eq_styles', defaultValue: {} });
  const [ready, setReady] = useState(false);
  const [set, setSet] = useState<string | null>(null);
  const [items, setItems] = useState<KitItem[]>([]);
  const [look, setLookState] = useState<Look>({});
  const [phase, setPhase] = useState<Phase>('idle');
  const [step, setStep] = useState<{ done: number; total: number; what: string }>({ done: 0, total: 0, what: '' });
  const [done, setDone] = useState<string[]>([]);
  const [opened, setOpened] = useState<{ key: string; label: string } | null>(null);   // (made before, opened to be textured; else the set being made)
  const [ui, setUi] = useState<Ui>({});
  const [places, setPlaces] = useState<string[]>([]);
  const [one, setOne] = useState<One | null>(null);
  const [brush, setBrush] = useState<Brush | null>(null);
  const [pictures, setPictures] = useState<Picture[]>([]);
  const picked = useRef(false);   // (a piece taken alone here, not opened in the editor's own tabs)
  const wait = useRef(new Map<number, { ok: (x: unknown) => void; no: (e: Error) => void }>());
  const next = useRef(1);
  const S = useRef({ items, look, phase, set, one, opened });
  S.current = { items, look, phase, set, one, opened };
  const queued = useRef<(() => void) | null>(null);   // (asked while the last one is still being put on)
  const poster = useRef(post);
  poster.current = post;
  const madeCb = useRef(onMade);
  madeCb.current = onMade;

  const cmd = useCallback(<T,>(name: string, ...args: unknown[]): Promise<T> => new Promise<T>((ok, no) => {
    const id = next.current++;
    wait.current.set(id, { ok: ok as (x: unknown) => void, no });
    if (!poster.current({ type: 'sf3d-kit', id, cmd: name, args })) { wait.current.delete(id); no(new Error('no editor')); }
  }), []);

  // another character, theme or language: the editor's page is a new one, nothing is on it
  const clear = () => { setItems([]); setLookState({}); setDone([]); setUi({}); setPlaces([]); setOne(null); picked.current = false; };
  useEffect(() => { setReady(false); setSet(null); setOpened(null); clear(); setPhase('idle'); queued.current = null; wait.current.clear(); }, [src]);

  const patch = (f: (x: KitItem) => boolean, p: Partial<KitItem>) => setItems((l) => l.map((x) => (f(x) ? { ...x, ...p } : x)));
  const fail = (e: unknown) => notifications.show({ color: 'rust', message: String((e as Error).message || e) });

  const heard = (d: { type?: string; re?: number; ok?: boolean; out?: unknown; error?: string; say?: Record<string, unknown> }) => {
    if (d.type === 'sf3d-kit-ready') {
      const o = d.out as { sets: KitSet[]; metals: Metal[]; styles: Record<string, { style: string; label: string }[]> };
      setSets(o.sets); setStyles(o.styles); setMetals(o.metals); setReady(true); return;
    }
    if (d.type === 'sf3d-kit') {
      const w = wait.current.get(d.re!);
      if (!w) return;
      wait.current.delete(d.re!);
      if (d.ok) w.ok(d.out); else w.no(new Error(d.error || '?'));
      return;
    }
    if (d.type !== 'sf3d-kit-say' || !d.say) return;
    const s = d.say as { type: string; done: number; total: number; piece?: string; item?: string; ok?: boolean; log?: string; stopped?: boolean; items?: { item: string; ok: boolean; log?: string }[] };
    if (s.type === 'build') { setStep({ done: s.done, total: s.total, what: s.piece || '' }); setPhase((p) => (p === 'idle' ? 'build' : p)); }
    else if (s.type === 'open') setStep({ done: s.done, total: s.total, what: '' });
    else if (s.type === 'undone') { const u = d.say as unknown as All & { look: Look | null }; setLookState(u.look || {}); takeAll(u); pics(u.changed); }
    else if (s.type === 'one') { if (picked.current) setOne(d.say as unknown as One); }
    else if (s.type === 'brush') setBrush((d.say as unknown as { brush: Brush }).brush);
    else if (s.type === 'make') { setStep({ done: s.done, total: s.total, what: s.item || '' }); patch((x) => x.item === s.item && x.state === 'queued', { state: 'making' }); }
    else if (s.type === 'piece') patch((x) => x.item === s.item, s.ok ? { state: 'made', error: undefined } : { state: 'failed', error: s.log });
    else if (s.type === 'paint') setStep({ done: s.done, total: s.total, what: s.item || '' });
    else if (s.type === 'made') {
      setPhase((p) => (p === 'make' ? 'idle' : p));
      patch((x) => x.state === 'queued' || x.state === 'making', { state: 'new' });
      const good = (s.items || []).filter((x) => x.ok).map((x) => x.item);
      if (good.length) {
        setDone(good);
        madeCb.current(S.current.items.filter((x) => x.on && x.item && (x.again || good.includes(x.item))).map((x) => x.item!), !S.current.opened);
        cmd<All>('all').then(takeAll).catch(() => {});
      }
      if (s.log) fail(new Error(s.log));
    }
  };

  const takeAll = (r: All | Built | null) => {
    if (!r) return;
    setUi(r.ui || {}); setPlaces(r.places || []);
    setItems((l) => r.items.map((q) => {
      const x: KitItem = l[q.i] ?? { piece: q.piece, style: '', label: '', on: true, state: 'made' };
      if (q.failed) return { ...x, state: 'failed', error: ('errs' in r && r.errs.find((e) => e.piece === x.piece)?.log) || x.error };
      return { ...x, piece: q.piece, item: q.item, of: q.of ?? x.of, thumb: q.thumb || x.thumb, on: q.on ?? x.on, again: q.again, look: q.look, drawn: q.drawn, brush: q.brush, error: undefined,
        state: x.state === 'queued' || x.state === 'making' ? x.state : r.changed.includes(q.i) ? 'new' : 'made' };
    }));
  };
  // small pictures of the pieces as they are now, once the last change is in
  const picLate = useRef<ReturnType<typeof setTimeout>>(undefined);
  const pics = (list?: number[]) => {
    clearTimeout(picLate.current);
    picLate.current = setTimeout(async () => {
      if (S.current.phase !== 'idle' || S.current.one) return;
      try { const p = await cmd<Record<number, string>>('thumbs', list && list.length ? list : null); setItems((l) => l.map((x, i) => (p[i] ? { ...x, thumb: p[i] } : x))); } catch { /* the old ones stay */ }
    }, 450);
  };
  const build = async (list: KitItem[], lk: Look, only?: number[]) => {
    setPhase('build');
    setStep({ done: 0, total: only ? only.length : list.length, what: '' });
    try {
      const b = await cmd<Built>('build', list.map((x) => ({ piece: x.piece, style: x.style })), Object.keys(lk).length ? lk : null, only ?? null);
      takeAll(b);
      for (const [i, x] of list.entries()) if (!x.on) await cmd('show', i, false);
    } catch (e) { fail(e); } finally {
      setPhase('idle');
      const q = queued.current;
      queued.current = null;
      if (q) setTimeout(q, 0);   // (once this state is in)
    }
  };
  const choose = (key: string) => {
    const s = sets.find((x) => x.set === key);
    if (!s) return;
    if (S.current.phase === 'build') { queued.current = () => choose(key); setSet(key); void cmd('stop'); return; }   // (the one being put on is let go)
    if (S.current.phase !== 'idle') return;
    const list = s.pieces.map((p) => ({ ...p, on: true, state: 'new' as const }));
    clear(); setOpened(null); setSet(key); setItems(list);
    void build(list, {});
  };
  const swap = (i: number, style: string, label: string) => {
    const list = S.current.items.map((x, k) => (k === i ? { ...x, style, label, on: true, item: undefined } : x));
    setItems(list);
    void build(list, S.current.look, [i]);
  };
  const add = (p: KitPiece) => {
    const list: KitItem[] = [...S.current.items, { ...p, on: true, state: 'new', extra: true }];
    setItems(list);
    void build(list, S.current.look, [list.length - 1]);
  };
  const show = (i: number, on: boolean) => { setItems((l) => l.map((x, k) => (k === i ? { ...x, on } : x))); cmd('show', i, on).catch(fail); };

  // a change of the set, or of the piece taken alone. A slider pulled, a colour dragged: the last one wins. The first one
  // on a set opened as it was made builds its pieces here: that is told by 'build' as it goes
  const late = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const change = (ms: number, name: string, ...args: unknown[]) => {
    clearTimeout(late.current.get(name));
    late.current.set(name, setTimeout(async () => {
      const alone = !!S.current.one;
      try {
        const r = await cmd<(All & One) | null>(name, ...args);
        if (!r) return;
        if (alone) setOne(r); else { takeAll(r); pics(r.changed); }
      } catch (e) { fail(e); } finally { setPhase((p) => (p === 'build' ? 'idle' : p)); }
    }, ms));
  };
  // (keys: a look given to a piece alone stays on it where the set's change does not touch it; null: all as it was made)
  const setLook = (p: Partial<Look> | null) => {
    if (S.current.one) {
      const now = S.current.one;
      setOne({ ...now, look: { ...now.look, ...p } });
      change(180, 'one', p);
      return;
    }
    const lk: Look = p ? { ...S.current.look, ...p } : {};
    for (const k of Object.keys(lk) as (keyof Look)[]) if (lk[k] === undefined) delete lk[k];
    setLookState(lk);
    S.current.look = lk;
    change(180, 'look', lk, p ? Object.keys(p) : null);
  };
  const setWear = (o: Wear) => {
    if (S.current.one) setOne({ ...S.current.one, wear: o }); else setUi((u) => ({ ...u, wear: o }));
    change(200, 'wear', o);
  };
  const setEmblem = (o: Emblem | null) => {
    if (S.current.one) setOne({ ...S.current.one, emblem: o }); else setUi((u) => ({ ...u, emblem: o }));
    change(200, 'emblem', o);
  };
  const setTool = (o: Partial<Brush>) => { cmd<Brush>('brush', o).then(setBrush).catch(fail); };
  const clean = (what: 'marks' | 'emblems') => change(0, 'clean', what);
  const loadPictures = () => { cmd<Picture[]>('pictures').then(setPictures).catch(() => {}); };
  const addPicture = async (name: string, png: string) => { try { setPictures(await cmd<Picture[]>('addPicture', name, png)); } catch (e) { fail(e); } };

  // pieces made before, opened together: a set of them or one
  const open = async (key: string, label: string, names: string[]) => {
    if (S.current.phase !== 'idle') return;
    clear(); setSet(null); setOpened({ key, label }); setPhase('open'); setStep({ done: 0, total: names.length, what: '' });
    try { takeAll(await cmd<All>('open', names)); } catch (e) { fail(e); setOpened(null); } finally { setPhase('idle'); }
  };
  // a piece opened by itself is taken at once, again after it was made or the step was left: there is no set to change
  // with it (asked by the panel whenever nothing is going on; one that does not open is not tried for ever)
  const not = useRef<object | null>(null);
  const lone = async () => {
    const o = S.current.opened;
    if (!o || o === not.current || S.current.items.length !== 1 || S.current.one || S.current.phase !== 'idle') return;
    not.current = o; await pick(0); if (picked.current) not.current = null;
  };
  // one piece of it taken alone (null: the whole again): the others stay round it
  const pick = async (i: number | null) => {
    if (S.current.phase !== 'idle' || (S.current.one ? S.current.one.i : null) === i) return;
    if (S.current.one) await back();
    if (i === null) { cmd('focus', -1).catch(() => {}); return; }
    setPhase('build'); setStep({ done: 0, total: 1, what: S.current.items[i]?.piece || '' });
    try {
      await new Promise((f) => setTimeout(f, 30));   // (the bar is shown: a glove takes a few seconds)
      if (await cmd<boolean>('edit', i)) { picked.current = true; setOne(await cmd<One>('oneNow')); setBrush(await cmd<Brush>('brush', { on: false })); await cmd('focus', i); }
    } catch (e) { fail(e); } finally { setPhase('idle'); }
  };
  // what is not as its file is, made again
  const apply = async () => {
    const r = S.current.one ? await back() : await cmd<All>('all').catch(() => null);
    const list = r ? r.changed.filter((i) => r.items[i] && r.items[i].on) : [];
    if (list.length) await make(false, list);
  };
  const make = async (keep: boolean, only?: number[]) => {
    setPhase('make');
    setDone([]);
    const mine = (x: KitItem, i: number) => x.on && x.state !== 'failed' && (!only || only.includes(i)), n = S.current.items.filter(mine).length;
    setStep({ done: 0, total: n, what: '' });
    setItems((l) => l.map((x, i) => (mine(x, i) ? { ...x, state: 'queued' } : x)));
    try {
      const r = await cmd<{ ok: boolean; items?: string[] }>('make', keep, only ?? null);
      if (!r.ok) { setPhase('idle'); patch((x) => x.state === 'queued', { state: 'new' }); return; }
      if (keep) { const st = await cmd<{ jobs: ({ item: string } | null)[] }>('state'); setItems((l) => l.map((x, i) => ({ ...x, item: st.jobs[i]?.item ?? x.item }))); }
    } catch (e) { fail(e); setPhase('idle'); }
  };
  const texture = async (o: { kinds: string[]; want: string; model: string; refs: string[] }) => {
    setPhase('texture');
    setStep({ done: 0, total: o.kinds.length, what: '' });
    const now = S.current.one ? S.current.one.look : { ...mainLook(S.current.items), ...S.current.look };
    const m = metals.find((x) => x.id === (now.made_mat || now.material));
    try {
      const r = await cmd<{ materials: Record<string, LibMat> }>('texture', { ...o, mat: m ? { id: m.id, label: m.label } : null });
      setPhase('idle');
      setLook({ libmat: { ...(now.libmat || {}), ...r.materials } });
    } catch (e) { fail(e); setPhase('idle'); }
  };
  const paint = async (o: { want: string; model: string }) => {
    const alone = S.current.one ? S.current.items[S.current.one.i]?.item : null;
    if (S.current.one) await back();
    const list = S.current.items.filter((x) => x.on && x.again && x.item && (!alone || x.item === alone)).map((x) => x.item!);   // (a piece ticked off is not painted)
    let more: number[] = [];
    setPhase('paint');
    setStep({ done: 0, total: list.length, what: '' });
    try {
      const r = await cmd<{ ok: boolean; items: { item: string; ok: boolean; log?: string }[]; again?: number[] }>('paint', { ...o, items: list });
      const bad = r.items.filter((x) => !x.ok);
      if (bad.length) fail(new Error(bad.map((x) => `${x.item}: ${x.log || '?'}`).join('\n')));
      if (r.items.some((x) => x.ok)) madeCb.current(list, false);
      more = r.again || [];
      takeAll(await cmd<All>('all'));
    } catch (e) { fail(e); } finally { setPhase('idle'); }
    if (more.length) await make(false, more); else pics();   // (the marks on them are laid over the new colours)
  };
  const close = async () => { setSet(null); setOpened(null); clear(); try { await cmd('close'); } catch { /* none open */ } };
  const edit = async (i: number) => { try { return await cmd<boolean>('edit', i); } catch (e) { fail(e); return false; } };
  const back = async (): Promise<All | null> => {   // a piece changed alone, here or in the editor's tabs: put on again with the others
    setPhase('build');
    setStep({ done: 0, total: 1, what: S.current.one ? S.current.items[S.current.one.i]?.piece || '' : '' });
    picked.current = false; setOne(null); setBrush(null);
    S.current.one = null;
    try { const b = await cmd<Built | null>('back'); takeAll(b); return b; } catch (e) { fail(e); return null; } finally { setPhase('idle'); }
  };
  return { ready, sets, metals, styles, set, opened, items, look, phase, step, done, ui, places, one, brush, pictures, choose, swap, add, show, setLook, setWear, setEmblem, setTool, clean, loadPictures, addPicture,
    open, pick, lone, apply, make, texture, paint, close, edit, back, cmd, heard, stop: () => { void cmd('stop'); } };
}
// the look the whole set is shown by: its main piece's
const MAIN = ['cuirass', 'hauberk', 'vest', 'tunic', 'tabard'];
export function mainLook(items: KitItem[]): Look { return (MAIN.map((k) => items.find((x) => x.on && x.piece === k)).find(Boolean) ?? items.find((x) => x.on))?.look ?? {}; }
export type Kit = ReturnType<typeof useKit>;

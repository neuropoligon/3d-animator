// A whole set of armour in the procedural editor, driven from the shell (tool/armour_set_maker.js through the adapter):
// a set is put on at once, its pieces are ticked, swapped, given one material and texture, then made in Blender in one
// go. The state stands here, above the screens, so it is still there after a piece was opened in the editor's own tabs.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocalStorage } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';

export interface KitPiece { piece: string; style: string; label: string }
export interface KitSet { set: string; label: string; look: Look | null; pieces: KitPiece[] }
export interface LibMat { source: string; id: string; name: string; size_cm: number; color: string; thumb?: string }
export interface Look { material?: string; detail?: string; trim?: string; tint?: string; cloth?: string; wear?: number; glow?: string; libmat?: Record<string, LibMat> }
export interface Of { slot: string; label: string; color: string }
export type ItemState = 'new' | 'queued' | 'making' | 'made' | 'failed';
export interface KitItem extends KitPiece { on: boolean; item?: string; thumb?: string; of?: Of[]; state: ItemState; error?: string; extra?: boolean }
export interface Metal { id: string; label: string; color: string; metal: boolean }
export type Phase = 'idle' | 'build' | 'make' | 'paint' | 'texture';
interface Built { ok: boolean; errs: { piece: string; log: string }[]; items: { i: number; item?: string; piece: string; again?: boolean; failed?: boolean; of?: Of[]; thumb?: string }[] }

export function useKit(post: (msg: object) => boolean, src: string | null, onMade: (items: string[]) => void) {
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
  const wait = useRef(new Map<number, { ok: (x: unknown) => void; no: (e: Error) => void }>());
  const next = useRef(1);
  const S = useRef({ items, look, phase, set });
  S.current = { items, look, phase, set };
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
  useEffect(() => { setReady(false); setSet(null); setItems([]); setLookState({}); setPhase('idle'); setDone([]); queued.current = null; wait.current.clear(); }, [src]);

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
    if (s.type === 'build') setStep({ done: s.done, total: s.total, what: s.piece || '' });
    else if (s.type === 'make') { setStep({ done: s.done, total: s.total, what: s.item || '' }); patch((x) => x.item === s.item && x.state === 'queued', { state: 'making' }); }
    else if (s.type === 'piece') patch((x) => x.item === s.item, s.ok ? { state: 'made', error: undefined } : { state: 'failed', error: s.log });
    else if (s.type === 'paint') setStep({ done: s.done, total: s.total, what: s.item || '' });
    else if (s.type === 'made') {
      setPhase((p) => (p === 'make' ? 'idle' : p));
      patch((x) => x.state === 'queued' || x.state === 'making', { state: 'new' });
      const good = (s.items || []).filter((x) => x.ok).map((x) => x.item);
      if (good.length) { setDone(good); madeCb.current(good); }
      if (s.log) fail(new Error(s.log));
    }
  };

  const take = (b: Built, only?: number[]) => setItems((l) => l.map((x, i) => {
    const q = b.items.find((y) => y.i === i);
    if (!q || (only && !only.includes(i))) return x;
    if (q.failed) return { ...x, state: 'failed', error: b.errs.find((e) => e.piece === x.piece)?.log };
    return { ...x, item: q.item, of: q.of, thumb: q.thumb || x.thumb, state: 'new', error: undefined };
  }));
  const build = async (list: KitItem[], lk: Look, only?: number[]) => {
    setPhase('build');
    setStep({ done: 0, total: only ? only.length : list.length, what: '' });
    try {
      const b = await cmd<Built>('build', list.map((x) => ({ piece: x.piece, style: x.style })), Object.keys(lk).length ? lk : null, only ?? null);
      take(b, only);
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
    setSet(key); setItems(list); setLookState({}); setDone([]);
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

  // a colour is dragged: the last one wins
  const late = useRef<ReturnType<typeof setTimeout>>(undefined);
  const setLook = (p: Partial<Look> | null) => {
    const lk: Look = p ? { ...S.current.look, ...p } : {};
    for (const k of Object.keys(lk) as (keyof Look)[]) if (lk[k] === undefined) delete lk[k];
    setLookState(lk);
    S.current.look = lk;
    clearTimeout(late.current);
    late.current = setTimeout(async () => {
      try {
        const r = await cmd<{ items: { i: number; of?: Of[] }[] } | null>('look', lk);
        if (!r) return;
        const pics = await cmd<Record<number, string>>('thumbs', null);
        setItems((l) => l.map((x, i) => ({ ...x, of: r.items.find((q) => q.i === i)?.of ?? x.of, thumb: pics[i] ?? x.thumb, state: x.state === 'made' ? 'new' : x.state })));
      } catch (e) { fail(e); }
    }, 180);
  };
  const make = async (keep: boolean) => {
    setPhase('make');
    setDone([]);
    const n = S.current.items.filter((x) => x.on && x.state !== 'failed').length;
    setStep({ done: 0, total: n, what: '' });
    setItems((l) => l.map((x) => (x.on && x.state !== 'failed' ? { ...x, state: 'queued' } : x)));
    try {
      const r = await cmd<{ ok: boolean; items?: string[] }>('make', keep);
      if (!r.ok) { setPhase('idle'); patch((x) => x.state === 'queued', { state: 'new' }); return; }
      if (keep) { const st = await cmd<{ jobs: ({ item: string } | null)[] }>('state'); setItems((l) => l.map((x, i) => ({ ...x, item: st.jobs[i]?.item ?? x.item }))); }
    } catch (e) { fail(e); setPhase('idle'); }
  };
  const texture = async (o: { kinds: string[]; want: string; model: string; refs: string[] }) => {
    setPhase('texture');
    setStep({ done: 0, total: o.kinds.length, what: '' });
    const m = metals.find((x) => x.id === (S.current.look.material ?? sets.find((s) => s.set === S.current.set)?.look?.material));
    try {
      const r = await cmd<{ materials: Record<string, LibMat> }>('texture', { ...o, mat: m ? { id: m.id, label: m.label } : null });
      setPhase('idle');
      setLook({ libmat: { ...(S.current.look.libmat || {}), ...r.materials } });
    } catch (e) { fail(e); setPhase('idle'); }
  };
  const paint = async (o: { want: string; model: string }) => {
    const list = done.filter((k) => S.current.items.some((x) => x.item === k && x.on));   // (a piece ticked off is not painted)
    setPhase('paint');
    setStep({ done: 0, total: list.length, what: '' });
    try {
      const r = await cmd<{ ok: boolean; items: { item: string; ok: boolean; log?: string }[] }>('paint', { ...o, items: list });
      const bad = r.items.filter((x) => !x.ok);
      if (bad.length) fail(new Error(bad.map((x) => `${x.item}: ${x.log || '?'}`).join('\n')));
      if (r.items.some((x) => x.ok)) madeCb.current(done);
    } catch (e) { fail(e); } finally { setPhase('idle'); }
  };
  const close = async () => { setSet(null); setItems([]); setLookState({}); setDone([]); try { await cmd('close'); } catch { /* none open */ } };
  const edit = async (i: number) => { try { return await cmd<boolean>('edit', i); } catch (e) { fail(e); return false; } };
  const back = async () => {   // a piece changed in the editor's tabs: put on again with the others
    setPhase('build');
    try {
      const b = await cmd<Built | null>('back');
      if (b) take(b, b.items.filter((x) => x.thumb || x.failed).map((x) => x.i));
    } catch (e) { fail(e); } finally { setPhase('idle'); }
  };
  return { ready, sets, metals, styles, set, items, look, phase, step, done, choose, swap, add, show, setLook, make, texture, paint, close, edit, back, cmd, heard, stop: () => { void cmd('stop'); } };
}
export type Kit = ReturnType<typeof useKit>;

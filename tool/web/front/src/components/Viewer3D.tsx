// A GLB in three.js (the same library as the app's editors): orbit, views, grid, wireframe, the collision proxy
// (Godot's <name>-colonly / -convcolonly nodes: hidden unless asked), a 1.75 m person beside it for scale (a capsule
// labelled so; the camera looks level from the model's middle, so it stands upright), «Loading… %» while it comes.
import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { Text, Tooltip } from '@mantine/core';
import { IconFocusCentered, IconGridDots, IconBox, IconUser, IconShape, IconBulb, IconBulbOff } from '@tabler/icons-react';
import { useT } from '../i18n';
import { useViewerTint } from './useViewerTint';
import { usePortrait, type PortraitState } from './livePortrait';
import { releasePortrait } from './releasePortrait';
import { fantasyField } from './fantasyProportions';
import type { Proportions } from './humanProportions';
import { useMotionPreview, type MotionPreview } from './useMotionPreview';
import {useFitPreview,type Preview} from '../autoFit/useFitPreview';
import {MeshCheck} from './MeshCheckPanel';
import LoadingVeil from './LoadingVeil';
const COLLISION = /-(conv)?colonly$/;
// the gauge's label: a sprite over the capsule, its text drawn on a canvas
function drawTag(sprite: THREE.Sprite, text: string) {
  const cv = document.createElement('canvas');
  cv.width = 512; cv.height = 112;
  const g = cv.getContext('2d')!;
  g.fillStyle = 'rgba(20, 24, 28, 0.72)';
  g.beginPath(); g.roundRect(4, 8, 504, 96, 22); g.fill();
  g.fillStyle = '#e8edf2'; g.font = '600 46px "Golos Text", "Segoe UI", sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, 256, 58);
  const old = sprite.material.map;
  sprite.material.map = new THREE.CanvasTexture(cv);
  sprite.material.map.colorSpace = THREE.SRGBColorSpace;
  sprite.material.needsUpdate = true;
  old?.dispose();
}
type View = 'front' | 'side' | 'back' | 'top';
export interface Measured { targets?: string[]; faces: number; size: [number, number, number] }
/** a part of the model's texture lit up: labels - a picture of the texture's size whose red channel is each texel's
 *  group number (0: none), group - the one shown, color - its tint */
export interface Tint { labels: string; group: number; color?: string }
// extras: more GLBs in the same place (the pieces a character wears, in its rest pose as it is: Equipment → Fitting
// room), each loaded once and shown or hidden; the camera frames the model alone
export interface Extra { url: string; visible: boolean }
interface Props { fitPreview?:Preview; url: string | null; empty?: string; onMeasured?: (m: Measured | null) => void; person?: boolean; tint?: Tint | null; extras?: Extra[]; morphs?: Record<string, number>; closeup?: boolean; gaze?: number; portrait?: PortraitState; motion?: MotionPreview | null; proportions?: Proportions }

//#GPT: show an automatic read-only scan with the loaded geometry.
//#GPT: play fitted morphs and their embedded clips on the same loaded scene.
export default function Viewer3D({ fitPreview, url, empty, onMeasured, person: personDefault = false, tint = null, extras, morphs, closeup, gaze, portrait, motion, proportions }: Props) {
  const t = useT();
  const host = useRef<HTMLDivElement>(null);
  const ctx = useRef<any>(null);
  const [busy, setBusy] = useState(false);
  const [pct, setPct] = useState<number | null>(null);
  const [failed, setFailed] = useState<string[]>([]);
  const [retry, setRetry] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [view, setView] = useState<View>('front');
  const [grid, setGrid] = useState(true);
  const [wire, setWire] = useState(false);
  const [col, setCol] = useState(false);
  const [person, setPerson] = useState(personDefault);
  const [light, setLight] = useState(true);
  const [liveSize,setLiveSize] = useState<number[]>();
  const [info, setInfo] = useState<Measured | null>(null);
  // the scene, once
  useEffect(() => {
    const el = host.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    // (at 1.0 the room light with the sun washes a texture out: an olive skin read ~8 L lighter than its picture,
    // so it looked yellow; 0.7 brought the lit face back to the picture's own lightness - measured in Lab. With
    // the room lit as three means it (below) the lit face holds the same L at 0.62, the shadows a little filled)
    renderer.toneMappingExposure = 0.95;   // (0.62 before the room was a studio: below)
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    // (the room is given the renderer: without it its lamp is 5 where r160's lights mean 900 - the room's walls
    // black, polished steel - Tripo's plates, metal 1, roughness 0.25 - mirrored them as black chrome)
    // («студия»: the room's walls at a quarter - its lamp - its light panels as they are; the exposure up so a lit skin
    // stays where it was. A near-mirror dark metal - a Tripo kit: base colour 0.25, roughness 0.06 - mirrored the
    // bright walls and showed near white, in Tripo's own dark studio it is dark steel (the user, 2026-12-19).
    // Measured: the goblin with silver plates L 48.7 -> 48.9, the dark kit 63.5 -> 38.8)
    const room = new RoomEnvironment(renderer);
    room.traverse((o) => { if ((o as THREE.Light).isLight) (o as THREE.Light).intensity *= 0.25; });
    scene.environment = pmrem.fromScene(room, 0.04).texture;
    const cam = new THREE.PerspectiveCamera(35, 1, 0.01, 500);
    const controls = new OrbitControls(cam, renderer.domElement);
    controls.enableDamping = true;
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(2, 4, 3);
    scene.add(sun, new THREE.AmbientLight(0xffffff, 0.25));
    const gridH = new THREE.GridHelper(10, 20, 0x9a8462, 0x55606c);   // (0.5 m cells; brass centre lines)
    (gridH.material as THREE.Material).transparent = true;
    (gridH.material as THREE.Material).opacity = 0.45;
    scene.add(gridH);
    const man = new THREE.Mesh(new THREE.CapsuleGeometry(0.2, 1.75 - 0.4, 6, 16),
      new THREE.MeshStandardMaterial({ color: 0x6f8fb0, transparent: true, opacity: 0.35, roughness: 0.9 }));
    man.visible = false;
    scene.add(man);
    const tag = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false }));
    tag.scale.set(0.82, 0.18, 1);
    tag.position.set(0, 1.75 / 2 + 0.16, 0);   // (over the capsule's top: it moves and hides with it)
    man.add(tag);
    const root = new THREE.Group();
    scene.add(root);
    const extra = new THREE.Group();
    scene.add(extra);
    const resize = () => {
      const w = el.clientWidth, h = el.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = '100%';
      renderer.domElement.style.height = '100%';
      cam.aspect = w / h;
      cam.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();
    let raf = 0;
    const tick = () => {
      const current=ctx.current;
      if (current?.updatePortrait) { current.updatePortrait(); current.updatePortrait=undefined; }
      controls.update();
      current?.animateRig?.();
      renderer.render(scene, cam);
      raf = requestAnimationFrame(tick);
    };
    ctx.current = { renderer, scene, cam, controls, gridH, man, tag, root, extra, extraOf: new Map<string, THREE.Object3D | null>(),
      box: new THREE.Box3(), loader: new GLTFLoader() };
    tick();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      renderer.dispose();
      pmrem.dispose();
      el.removeChild(renderer.domElement);
    };
  }, []);

  const currentView = useRef({ view, closeup });
  currentView.current = { view, closeup };
  //#GPT: centre portrait views on the pilot's face while retaining the normal framing elsewhere.
  const frame = (v: View = view) => {
    const c = ctx.current;
    if (!c) return;
    const box: THREE.Box3 = currentView.current.closeup
      ? new THREE.Box3(new THREE.Vector3(-.09, .795, -.047), new THREE.Vector3(.09, 1.005, .081))
      : c.box.isEmpty() ? new THREE.Box3(new THREE.Vector3(-0.5, 0, -0.5), new THREE.Vector3(0.5, 1, 0.5)) : c.box.clone();
    if(currentView.current.closeup && proportions?.species) {
      const field=fantasyField(proportions);
      for(const v of [box.min,box.max]) field.move(v).multiplyScalar(field.scale);
    }
    if (c.man.visible) box.union(new THREE.Box3().setFromObject(c.man));
    const centre = box.getCenter(new THREE.Vector3());
    const r = box.getSize(new THREE.Vector3()).length() / 2 || 1;
    const d = r / Math.sin(THREE.MathUtils.degToRad(c.cam.fov / 2)) * 1.05;
    // (level from the middle: what stands upright on the screen stands upright, the capsule too)
    const dir = { front: [0, 0, 1], side: [1, 0, 0], back: [0, 0, -1], top: [0, 1, 0.001] }[v];
    c.cam.position.copy(centre).add(new THREE.Vector3(...dir).normalize().multiplyScalar(d));
    c.cam.near = d / 100;
    c.cam.far = d * 20;
    c.cam.updateProjectionMatrix();
    c.controls.target.copy(centre);
    c.controls.update();
  };

  // the model
  useEffect(() => {
    const c = ctx.current;
    if (!c) return;
    const preserveCamera = closeup !== undefined && !c.box.isEmpty();
    c.fitScene=undefined;
    c.root.clear();
    c.box.makeEmpty();
    setInfo(null);
    setLiveSize(undefined);
    onMeasured?.(null);
    setErr(null);
    if (!url) { frame(); return; }
    let alive = true;
    setBusy(true);
    setPct(null);
    c.loader.load(url, (g: any) => {
      if (!alive) { if (closeup !== undefined) releasePortrait(g.scene); return; }
      const scene: THREE.Object3D = g.scene;
      const targets = new Set<string>();
      let faces = 0;
      scene.traverse((o: any) => {
        if (COLLISION.test(o.name || '')) { o.userData.collision = true; o.visible = col; return; }
        if (o.isMesh) {
          let inCol = false;
          o.traverseAncestors((a: any) => { if (a.userData.collision) inCol = true; });
          if (inCol) return;
          Object.keys(o.morphTargetDictionary ?? {}).forEach(name => targets.add(name));
          const gi = o.geometry;
          faces += gi.index ? gi.index.count / 3 : gi.attributes.position.count / 3;
        }
      });
      c.fitScene=g;
      c.root.add(scene);
      scene.updateMatrixWorld(true);
      const box = new THREE.Box3();
      scene.traverse((o: any) => {
        if (!o.isMesh) return;
        let inCol = false;
        o.traverseAncestors((a: any) => { if (a.userData.collision) inCol = true; });
        if (!inCol) box.expandByObject(o);
      });
      c.box.copy(box);
      if(fitPreview) c.box.union(new THREE.Box3().setFromCenterAndSize(box.getCenter(new THREE.Vector3()),
        new THREE.Vector3().fromArray(fitPreview.fit.size)));
      const size = box.getSize(new THREE.Vector3());
      c.gridH.position.y = box.min.y;
      c.man.position.set(box.min.x - 0.45, box.min.y + 1.75 / 2, box.getCenter(new THREE.Vector3()).z);
      const m: Measured = { targets: [...targets], faces: Math.round(faces), size: [size.x, size.y, size.z] };
      setInfo(m);
      onMeasured?.(m);
      applyLook();
      if (!preserveCamera) frame(currentView.current.view);
      setBusy(false);
    }, (e: ProgressEvent) => { if (alive && e.total) setPct(Math.round((100 * e.loaded) / e.total)); },
    (e: any) => { if (alive) { setErr(String(e?.message || e)); setBusy(false); } });
    return () => { alive = false; if (closeup !== undefined) releasePortrait(c.root); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url]);
  useFitPreview(ctx,info,fitPreview);
  usePortrait(ctx,info,portrait,morphs,gaze,proportions);
  useMotionPreview(ctx,info,motion,proportions,box=>{
    const c=ctx.current;
    //#GPT: preserve manual zoom as either metre-scale fantasy rig grows to three metres.
    const framing=(b:THREE.Box3)=>Math.max(proportions?.species?1.12:1.90,b.max.y-b.min.y,
      proportions?.species?(b.max.x-b.min.x)/Math.max(.9,c.cam.aspect*1.14):0);
    const ratio=framing(box)/framing(c.box);
    if(!currentView.current.closeup && ratio!==1) c.cam.position.sub(c.controls.target).multiplyScalar(ratio).add(c.controls.target);
    const dy=(box.max.y-c.box.max.y)/2;
    c.box.copy(box);
    if(currentView.current.closeup) frame(currentView.current.view);
    else { c.controls.target.y+=dy; c.cam.position.y+=dy; }
    setLiveSize(box.getSize(new THREE.Vector3()).toArray());
  });

  // the extras: the ones not loaded yet loaded, the ones gone taken out, each shown as asked
  const extrasKey = (extras || []).map((x) => `${x.url}|${x.visible ? 1 : 0}`).join('\n');
  useEffect(() => {
    const c = ctx.current;
    if (!c) return;
    const want = new Map((extras || []).map((x) => [x.url, x.visible]));
    for (const [u, o] of [...c.extraOf.entries()]) {
      if (!want.has(u)) { if (o) c.extra.remove(o); c.extraOf.delete(u); }
    }
    setFailed(prev => prev.filter(u => want.has(u)));
    want.forEach((vis, u) => {
      if (!vis && !c.extraOf.has(u)) return;
      if (c.extraOf.has(u)) { const o = c.extraOf.get(u); if (o) o.visible = vis; return; }
      c.extraOf.set(u, null);   // (loading)
      c.loader.load(u, (g: any) => {
        if (!c.extraOf.has(u)) return;   // (dropped meanwhile)
        const o: THREE.Object3D = g.scene;
        o.traverse((m: any) => { if (COLLISION.test(m.name || '')) m.visible = false; });
        c.extraOf.set(u, o);
        c.extra.add(o);
        const now = (extrasRef.current || []).find((x) => x.url === u);
        o.visible = now ? now.visible : vis;
        applyLook();
        setFailed(prev => prev.filter(x => x !== u));
      }, undefined, () => {
        if (ctx.current !== c || !c.extraOf.has(u)) return;
        c.extraOf.delete(u);
        setFailed(prev => [...new Set([...prev, u])]);
      });
    });
  }, [extrasKey, retry]); // eslint-disable-line react-hooks/exhaustive-deps
  const extrasRef = useRef(extras);
  extrasRef.current = extras;

  const applyLook = () => {
    const c = ctx.current;
    if (!c) return;
    c.gridH.visible = grid;
    c.man.visible = person;
    for (const g of [c.root, c.extra]) g.traverse((o: any) => {
      if (o.userData.collision) {
        o.visible = col;
        o.traverse((m: any) => { if (m.isMesh) m.material = new THREE.MeshBasicMaterial({ color: 0xff8a3d, wireframe: true, transparent: true, opacity: 0.7 }); });
      } else if (o.isMesh && o.material) {
        // (the light off: the colours as the texture holds them, no shading - each material's own unlit twin)
        if (!o.userData.lit) o.userData.lit = o.material;
        if (!light && !o.userData.flat) {
          const flat = (m: any) => new THREE.MeshBasicMaterial({ map: m.userData?.origMap ?? m.map ?? null, color: m.color ?? 0xffffff,
            vertexColors: !!m.vertexColors, transparent: !!m.transparent, opacity: m.opacity ?? 1, alphaTest: m.alphaTest ?? 0,
            alphaMap: m.alphaMap ?? null, side: m.side ?? THREE.FrontSide, name: m.name });
          o.userData.flat = Array.isArray(o.userData.lit) ? o.userData.lit.map(flat) : flat(o.userData.lit);
        }
        o.material = light ? o.userData.lit : o.userData.flat;
        for (const mat of Array.isArray(o.material) ? o.material : [o.material]) mat.wireframe = wire;
      }
    });
  };
  useEffect(() => { if (ctx.current) drawTag(ctx.current.tag, t('web.v_person_tag')); }, [t]);
  useEffect(applyLook, [grid, wire, col, person, light]);
  useViewerTint(ctx,tint,info);
  useEffect(() => { frame(view); }, [view, person, closeup]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {   // F: the model in the frame again
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (e.code === 'KeyF' && !e.ctrlKey && !e.metaKey && !['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) frame();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
  const fmt = (x: number) => x.toFixed(x < 1 ? 2 : 1);
  const views: [View, string][] = [['front', t('ag.view_front')], ['side', t('ag.view_side')], ['back', t('ag.view_back')], ['top', t('web.view_top')]];
  const toggles: [boolean, () => void, string, typeof IconGridDots][] = [
    [grid, () => setGrid(!grid), t('web.v_grid'), IconGridDots], [wire, () => setWire(!wire), t('web.v_wire'), IconShape],
    [col, () => setCol(!col), t('web.v_collision'), IconBox], [person, () => setPerson(!person), t('web.v_person'), IconUser],
    [!light, () => setLight(!light), t(light ? 'web.v_light_off' : 'web.v_light_on'), light ? IconBulb : IconBulbOff]];
  return (
    <div className="viewer">
      <div className="viewer-canvas" ref={host} />
      <div className="viewer-tools" role="toolbar">
        {views.map(([v, label]) => <button key={v} type="button" className={'vt' + (view === v ? ' on' : '')} onClick={() => setView(v)}>{label}</button>)}
        <span className="sep" />
        <Tooltip label={t('web.v_frame')}><button type="button" className="vt icon" onClick={() => frame()} aria-label={t('web.v_frame')}><IconFocusCentered size={16} /></button></Tooltip>
        {toggles.map(([on, act, label, I]) => (
          <Tooltip key={label} label={label}><button type="button" className={'vt icon' + (on ? ' on' : '')} onClick={act} aria-label={label} aria-pressed={on}><I size={16} /></button></Tooltip>))}
      </div>
      {info && (
        <div className="viewer-badge">
          <span>{info.faces.toLocaleString()}<em>{t('web.v_faces_unit')}</em></span>
          <span>{(fitPreview ? info.size.map((x,i)=>THREE.MathUtils.lerp(x,fitPreview.fit.size[i],fitPreview.value))
          :liveSize??info.size).map(fmt).join(' × ')}<em>{t('web.m')}</em></span>
          <MeshCheck scene={ctx.current?.fitScene?.scene}/>
        </div>
      )}
      {!url && empty && <Text className="viewer-empty">{empty}</Text>}
      {busy && <LoadingVeil text={t('web.loading_model')} pct={pct} />}
      {failed.some(u => extras?.some(x => x.url === u && x.visible)) &&
        <button type="button" className="vt" style={{position:'absolute', bottom:12, left:12, zIndex:3}}
          onClick={() => setRetry(n => n + 1)}>{t('web.eq_retry')} · {failed.filter(u => extras?.some(x => x.url === u && x.visible)).map(u => u.split('/').pop()?.split('?')[0]).join(', ')}</button>}
      {err && <Text className="viewer-empty" c="rust.4">{t('web.v_failed', err)}</Text>}
    </div>
  );
}

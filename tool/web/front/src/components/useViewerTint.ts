import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import type { Tint } from './Viewer3D';

const pixelsOf = (src: CanvasImageSource, w: number, h: number) => {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const x = c.getContext('2d', { willReadFrequently: true })!;
  x.imageSmoothingEnabled = false;
  x.drawImage(src, 0, 0, w, h);
  return x.getImageData(0, 0, w, h);
};
const loadImg = (url: string) => new Promise<HTMLImageElement>((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = url; });

//#GPT: keep material highlighting separate from live character edits.
export function useViewerTint(ctx: {current:any}, tint: Tint | null, info: unknown) {
  // a group of the texture lit up on the model (Model materials: the row under the mouse); the textures made once per
  // group and kept, the model's own map back when nothing is pointed at
  const tintCache = useRef<{ url: string | null; labels: ImageData | null; made: Map<string, THREE.Texture> }>({ url: null, labels: null, made: new Map() });
  useEffect(() => {
    const c = ctx.current;
    if (!c) return;
    let alive = true;
    const maps: { o: any; slot: any }[] = [];
    c.root.traverse((o: any) => {
      if (!o.isMesh || o.userData.collision) return;
      for (const m of [o.userData.lit, o.userData.flat, o.material].flat().filter(Boolean)) {
        if (m.map || m.userData?.origMap) maps.push({ o, slot: m });
      }
    });
    const restore = () => { for (const { slot } of maps) if (slot.userData?.origMap) { slot.map = slot.userData.origMap; slot.needsUpdate = true; } };
    if (!tint) { restore(); return; }
    (async () => {
      const tc = tintCache.current;
      for (const { slot } of maps) {
        const orig: THREE.Texture = slot.userData?.origMap || slot.map;
        slot.userData = { ...slot.userData, origMap: orig };
        const img: any = orig.image;
        if (!img?.width) continue;
        const W = img.width, H = img.height;
        if (tc.url !== tint.labels || !tc.labels || tc.labels.width !== W) {
          tc.url = tint.labels; tc.made.clear();
          tc.labels = pixelsOf(await loadImg(tint.labels), W, H);
        }
        const key = `${orig.uuid}/${tint.group}`;
        let tex = tc.made.get(key);
        if (!tex) {
          const base = pixelsOf(img, W, H), lab = tc.labels!.data, px = base.data;
          const col = new THREE.Color(tint.color || '#ff8a3d');
          const cr = col.r * 255, cg = col.g * 255, cb = col.b * 255;
          for (let i = 0; i < px.length; i += 4) {
            if (lab[i] === tint.group) {   // (the group: its own colours, brighter, a little of its tint)
              px[i] = Math.min(255, px[i] * 0.75 + cr * 0.45); px[i + 1] = Math.min(255, px[i + 1] * 0.75 + cg * 0.45); px[i + 2] = Math.min(255, px[i + 2] * 0.75 + cb * 0.45);
            } else {   // (the rest: dark and grey)
              const g = (px[i] + px[i + 1] + px[i + 2]) / 3 * 0.25;
              px[i] = g; px[i + 1] = g; px[i + 2] = g;
            }
          }
          const cv = document.createElement('canvas');
          cv.width = W; cv.height = H;
          cv.getContext('2d')!.putImageData(base, 0, 0);
          tex = new THREE.CanvasTexture(cv);
          tex.flipY = orig.flipY; tex.colorSpace = orig.colorSpace; tex.wrapS = orig.wrapS; tex.wrapT = orig.wrapT;
          tex.channel = orig.channel;
          tc.made.set(key, tex);
        }
        if (!alive) return;
        slot.map = tex; slot.needsUpdate = true;
      }
    })().catch(() => restore());
    return () => { alive = false; };
  }, [tint?.labels, tint?.group, tint?.color, info]); // eslint-disable-line react-hooks/exhaustive-deps
}

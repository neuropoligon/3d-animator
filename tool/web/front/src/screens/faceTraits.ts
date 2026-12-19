import type { Vector3 } from 'three';

// Stored as deformation from the pilot. The UI shows the complementary goblin percentage.
export const traits = { earStyle: 0, ears: 0, nose: 0, earSize: 0, earAngle: 0, noseWidth: 0, noseTip: 0 };
type Traits = typeof traits;
function fade(t: number) {
  const x = Math.min(1, Math.max(0, t));
  return x*x*(3-2*x);
}

//#GPT: bend the two pinnae along their oblique axes. Keep the ear roots and skull fixed.
const silhouettes = [
  // Additional length toward the back, rise, curvature of the free end (metres).
  [0,0,0], [0,0,0], [.002,-.004,0], [-.003,.009,.004],
  [-.009,.055,.014], [.011,.004,-.007], [.036,-.007,-.009], [-.004,.032,.003],
] as const;
export const earAmounts = [0,100,75,64,0,10,0,23];

export function pinna(p: Vector3, f: Traits) {
  const x = Math.abs(p.x), y = p.y, z = p.z;
  if (x <= .041 || y <= .88 || y >= .97 || z >= .015) return;
  const mask = fade((x-.041)/.017)*fade((y-.88)/.012)*fade((.97-y)/.016)*fade((.015-z)/.016);
  const t = Math.max(0, (x-z-.058)*.5);
  const round = mask*f.ears/100;
  const size = mask*f.earSize/100*(1-.65*round);
  const angle = mask*f.earAngle/100*(1-.5*round);
  const shortened = t*.79-.006*Math.tanh(t/.011);
  const tip = fade((t-.012)/.035);
  const curl = fade((t-.023)/.023);
  const radial = (y-.921)*fade(t/.013);
  const reach = t-round*shortened;
  const upper = fade((y-.922)/.027);
  const bend = fade((t-.015)/.036)*fade((y-.913)/.031);
  p.x += Math.sign(p.x)*(-round*(shortened+.005*tip+.002*curl+.004*upper)+.15*size*reach+.18*angle*reach);
  p.y += -round*(.19*radial+.002*tip+.001*curl+.004*bend)+.15*size*radial;
  p.z += round*(shortened-.005*tip-.001*curl+.002*upper+.001*bend)-.15*size*reach+.18*angle*reach;
  // Round the helix in side view with a smooth compression outside an ellipse.
  const up = Math.max(0, p.y-.924);
  const back = Math.min(0, p.z+.013);
  const r = Math.hypot(up/.017,back/.013);
  if (r > .7) {
    const k = .62*round*(r-.7-.35*Math.tanh((r-.7)/.35))/r;
    p.y -= k*up;
    p.z -= k*back;
  }
  const [length, rise, curve] = silhouettes[f.earStyle] ?? silhouettes[0];
  const along = mask*Math.max(0,(t-.004)/.042);
  const extension = length*along + curve*along*(1-along);
  p.x += Math.sign(p.x)*extension;
  p.z -= extension;
  p.y += rise*along;
}

//#GPT: lift the hooked tip, narrow the wings and reduce projection without moving the lip inserts.
export function nasal(p: Vector3, f: Traits) {
  const { x, y, z } = p;
  if (z <= .057 || y <= .887 || y >= .943 || Math.abs(x) >= .026) return;
  const mid = fade((.026-Math.abs(x))/.011);
  const mask = fade((y-.887)/.012)*fade((.943-y)/.018)*fade((z-.057)/.014)*mid;
  // A near-straight bridge, rounded tip and a short columella above the upper lip.
  const tip = fade((z-.069)/.015)*fade((.918-y)/.021);
  const change = f.nose/100;
  const bridge = fade((y-.906)/.018);
  const underside = fade((.902-y)/.009)*fade((z-.069)/.015);
  p.x += mask*x*(-.26*change+.115*f.noseWidth/100);
  p.y += tip*(.006*change+.0014*f.noseTip/100);
  p.z -= change*((.004+.002*bridge)*mask*fade((z-.06)/.018)+.002*underside);
}

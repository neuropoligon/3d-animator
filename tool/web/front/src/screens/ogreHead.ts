import { matchHead } from './matchHead';
import type { Vector3 } from 'three';

function smooth(v:number) {
  const x=Math.max(0,Math.min(1,v));
  return x*x*(3-2*x);
}

//#GPT: widen the jaw and neck as one silhouette while leaving the eye pivot and lip seam intact.
export function ogreHead(p:Vector3, level:number) {
  const {x,y,z}=p, a=Math.abs(x);
  if(y<.805 || a>.153) return p;
  const gain=level*.01;
  const head=smooth((y-.805)/.05);
  const lower=head*smooth((.924-y)/.038);
  const front=smooth((z+.025)/.07);
  const jaw=lower*(.52+.48*front);
  const neck=smooth((y-.805)/.058)*smooth((.888-y)/.044)*smooth((.05-z)/.042);
  const lip=smooth((.878-y)/.012)*smooth((y-.837)/.023)*smooth((z-.029)/.024);
  const corner=smooth((a-.006)/.011)*smooth((.031-a)/.009)*front;
  const chin=smooth((.879-y)/.019)*smooth((y-.817)/.033)*front;
  const cheek=smooth((a-.021)/.023)*smooth((.925-y)/.018)*smooth((y-.837)/.037);
  const brow=smooth((y-.933)/.012)*Math.exp(-(((y-.949)/.015)**2))*smooth((z-.024)/.034);
  const skull=head*smooth((y-.924)/.04);
  const nose=smooth((z-.057)/.016)*smooth((.028-a)/.015)*smooth((y-.885)/.009)*smooth((.937-y)/.022);
  const ear=smooth((a-.046)/.045)*smooth((y-.87)/.022)*smooth((.97-y)/.019);
  const side=smooth((a-.030)/.031)*head;
  const base=Math.min(a,.044);
  const blunt=smooth((z-.071)/.014)*smooth((.915-y)/.016);
  const jowl=smooth((.878-y)/.017)*smooth((y-.821)/.029)*smooth((z+.014)/.043);
  const width=.011*Math.tanh(a/.019)*jowl+base*(.58*jaw+.17*skull+.08*cheek*front+.31*neck);
  const bridge=smooth((y-.933)/.017)*smooth((.969-y)/.022)*smooth((z-.023)/.034);
  const scowl=bridge*(1-smooth((a-.01)/.029));
  const sweep=smooth((y-.848)/.026)*smooth((.937-y)/.033);
  const pad=smooth((.042-a)/.020)*front;
  p.x += gain*(Math.sign(x)*(width+.005*side-.018*ear)+x*.34*nose);
  p.y += gain*(-.008*lower-.006*chin-.002*brow+.011*nose+.005*blunt-.003*scowl+.005*ear-.005*corner*lip+.002*pad*lip);
  p.z += gain*(.014*lower*front+.011*chin+.005*cheek*front+.004*brow+.003*scowl-.004*blunt+.006*lip+.005*sweep*pad-.52*Math.max(0,z-.063)*nose);
  // //#GPT: raise the underside into the alar base and round the front back toward the bridge.
  const tip=smooth((z-.066)/.025)*smooth((.920-y)/.022);
  const septum=smooth((z-.059)/.012)*smooth((y-.886)/.012)*smooth((.918-y)/.017)*smooth((.018-a)/.009);
  p.y += gain*.0065*tip;
  p.z += gain*(.002*septum+.0008*tip);
  return matchHead(p,gain);
}

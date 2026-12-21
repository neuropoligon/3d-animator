import {projectHead} from './faceSurface';
import {colors,type faceMap} from './faceMap';
import {shade} from './faceShade';

export type FaceAnalysis=ReturnType<typeof faceMap>;
export type Layer='clean'|'marks'|'dense';

//#GPT: depth-test landmarks in each camera so far-side markers stay hidden.
export function paintFace(canvas:HTMLCanvasElement,map:FaceAnalysis,angle:number,layer:Layer) {
  const size=canvas.width,sin=Math.sin(angle),cos=Math.cos(angle);
  let min=Infinity,max=-Infinity;
  for(const f of map.head.faces) for(const p of [f.a,f.b,f.c]) {
    if(p.y>map.cy*1.53) continue;
    const x=p.x*cos-(p.z-map.cz)*sin;
    min=Math.min(min,x);max=Math.max(max,x);
  }
  const offset=(max+min)*.5;
  const view=projectHead(map.head,size,angle,offset*cos,map.cy,Math.max(map.span,(max-min)*1.09),map.cz-offset*sin);
  const c=canvas.getContext('2d')!;
  const pixels=c.createImageData(size,size);
  pixels.data.set(shade(view));c.putImageData(pixels,0,0);
  if(layer==='clean')return;
  const dense=layer==='dense';
  for(const a of dense?map.dense:map.marks) {
    const v=view.project(map.head.local(a.xyz));
    const i=Math.round(v.x)+size*Math.round(v.y);
    if((view.z[i]-v.z)*view.scale>2.8) continue;
    const r=size*(dense?.00185:.0054);
    c.beginPath();c.arc(v.x,v.y,r,0,Math.PI*2);
    c.fillStyle='region' in a?colors[a.region as keyof typeof colors]:'#53e1ff';
    if(!dense) {
      c.lineWidth=r*.94;c.strokeStyle='#09121f';c.stroke();
      if('estimated' in a && a.estimated) {
        c.lineWidth=r*.51;c.strokeStyle=c.fillStyle;c.stroke();
        continue;
      }
    }
    c.fill();
  }
}

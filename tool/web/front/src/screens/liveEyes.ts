import type { Parts } from './PartFields';

//#GPT: the same polar coordinates and iris falloff as eye_tex.py, evaluated on the edited eye only.
export function eyeMap(q: Parts) {
  const canvas = document.createElement('canvas');
  const w = canvas.width = 512, h = canvas.height = 256;
  const ctx = canvas.getContext('2d')!, img = ctx.createImageData(w,h);
  const anime = q.eye_style === 'anime';
  const radius = (q.iris_size || (anime ? 50 : 32))*Math.PI/180;
  const rgb = [1,3,5].map(i=>parseInt(q.iris.slice(i,i+2),16));
  const white = [237+5*q.sclera,232-13*q.sclera,222-82*q.sclera];
  const clamp = (x:number)=>Math.max(0,Math.min(1,x));
  for (let j=0; j<h; j++) {
    const theta = Math.PI*(j+.5)/h, r = theta/radius;
    const back = clamp((theta-radius)/(Math.PI-radius));
    const s = Math.sin(theta)/Math.sin(radius);
    for (let i=0;i<w;i++) {
      const ph = 2*Math.PI*(i+.5)/w, index=4*(j*w+i);
      img.data[index+3]=255;
      if (r >= 1.08) {
        for(let c=0;c<3;c++) img.data[index+c]=white[c]*(1-.18*back)+(c===0?15*back:0);
        continue;
      }
      const x = s*Math.cos(ph), y = s*Math.sin(ph);
      const pupil = q.slit ? (x/(q.pupil*.35))**2+(y/.95)**2<1 : r<q.pupil;
      const fib = .5+.5*Math.sin(ph*90+3*Math.sin(ph*7))*Math.sin(ph*41+r*6);
      const light = anime ? (.84+.05*fib)*Math.max(.15,1-.9*clamp(y)**1.3+.25*clamp(-y))
        : (.35+.65*(.55+.45*fib)*(1.1-.5*r))*(1.25-.35*r);
      const glint = anime ? clamp(1.4-Math.min(Math.hypot(x+.38,y-.38)/.24,Math.hypot(x-.32,y+.32)/.11))**.6 : 0;
      const edge=clamp((r-1)/.08);
      for(let c=0;c<3;c++) {
        const color = pupil ? 4 : rgb[c]*light*(1-.75*clamp((r-.86)/.14));
        img.data[index+c]=(color*(1-edge)+white[c]*edge)*(1-glint)+255*glint;
      }
    }
  }
  ctx.putImageData(img,0,0);
  if (!anime) for(let k=0;k<Math.round(24*q.veins);k++) {
    ctx.beginPath();
    for(let j=Math.ceil(radius*h/Math.PI*1.1);j<h;j++) {
      const x=((k*.618+.07)%1)*w+(3+k%4)*Math.sin(j*.06+k*7);
      ctx.lineTo(x,j);
    }
    ctx.lineWidth=.85; ctx.strokeStyle='rgba(158,31,31,.45)'; ctx.stroke();
  }
  return canvas;
}

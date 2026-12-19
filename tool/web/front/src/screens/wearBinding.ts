import type { Region } from './wearCatalog';

const N=32, cell=.028;
const bucket=(x:number,y:number,z:number)=>(x*128+y)*128+z;
const clamp=(v:number)=>Math.max(0,Math.min(1,v));
const smooth=(v:number)=>clamp(v)**2*(3-2*clamp(v));

//#GPT: keep the neckline away from the face and the cuirass off the arms.
function accept(region:Region,x:number,y:number,z:number) {
  switch(region) {
    case 'forearm':return x>.195 && x<.403 && y>.68;
    case 'torso':return x<.12 && y>.52 && y<.85;
    case 'legs':return y<.66;
    case 'foot':return y<.215;
    case 'head':return y>.79 && !(x>.055 && y>.884) && z<.067;
    case 'garment':return y>.34 && y<.857 && x<.382;
    default:return true;
  }
}

//#GPT: interpolate offsets in the original pilot's skin, not from already widened arms.
// Filtering by region keeps the rim of the cuirass off the arms, jaw and ears.
export function binding(points:Float32Array, pilot:Float32Array, region:Region) {
  const count=points.length/3, index=new Int32Array(count*N), weight=new Float32Array(count*N);
  const bins=new Map<number,number[]>();
  for(let i=0;i<pilot.length;i+=3) {
    const x=pilot[i],y=pilot[i+1],z=pilot[i+2];
    if(!accept(region,Math.abs(x),y,z)) continue;
    const k=bucket(Math.floor(x/cell),Math.floor(y/cell),Math.floor(z/cell));
    if(!bins.has(k)) bins.set(k,[]);
    bins.get(k)!.push(i);
  }
  const radius=region==='forearm' || region==='foot' ? .009 : .016;
  for(let i=0;i<count;i++) {
    const x=points[i*3],y=points[i*3+1],z=points[i*3+2],base=i*N;
    const last=base+N-1;
    weight.fill(10,base,last+1);
    const cx=Math.floor(x/cell),cy=Math.floor(y/cell),cz=Math.floor(z/cell);
    const split=region==='foot'||(region==='legs' && y<.425);
    for(let r=1;r<=4;r++) {
      for(let bx=-r;bx<=r;bx++) for(let by=-r;by<=r;by++) for(let bz=-r;bz<=r;bz++) {
        if(r>1 && Math.max(Math.abs(bx),Math.abs(by),Math.abs(bz))<r) continue;
        const candidates=bins.get(bucket(cx+bx,cy+by,cz+bz));
        if(!candidates) continue;
        for(const j of candidates) {
          if(split && x*pilot[j]<0) continue;
          const dx=x-pilot[j],dy=y-pilot[j+1],dz=z-pilot[j+2];
          const d=dx*dx+dy*dy+dz*dz;
          if(d>=weight[last]) continue;
          let at=last;
          while(at>base && d<weight[at-1]) {
            weight[at]=weight[at-1];index[at]=index[at-1];at--;
          }
          weight[at]=d;index[at]=j;
        }
      }
      if(weight[last]<(cell*r)**2) break;
    }
    const nearest=weight[base];
    if(nearest>.01 || weight[last]===10) throw Error('Equipment outside the pilot surface');
    // Taper to zero at the last neighbour to keep adjacent metal and seam vertices coherent.
    const extent=Math.max(1e-8,weight[last]-nearest);
    let sum=0;
    for(let k=base;k<=last;k++) {
      const r=(weight[k]-nearest)/(radius*radius);
      weight[k]=((1-(weight[k]-nearest)/extent)/(1+r))**2; sum+=weight[k];
    }
    for(let k=base;k<=last;k++) weight[k]/=sum;
  }
  function project(field:Float32Array) {
    const delta=new Float32Array(points.length);
    for(let i=0;i<count;i++) {
      let x=0,y=0,z=0;
      for(let k=i*N;k<(i+1)*N;k++) {
        const j=index[k],w=weight[k];
        x+=w*field[j];y+=w*field[j+1];z+=w*field[j+2];
      }
      delta[i*3]=x;delta[i*3+1]=y;delta[i*3+2]=z;
    }
    return delta;
  }
  function influence(bones:ArrayLike<number>,skin:Float32Array) {
    const joints=new Uint16Array(count*4),weights=new Float32Array(count*4);
    const all=new Float32Array(65);
    for(let i=0;i<count;i++) {
      all.fill(0);
      for(let k=i*N;k<(i+1)*N;k++) {
        const j=index[k]/3*4;
        for(let l=j;l<j+4;l++) all[bones[l]]+=skin[l]*weight[k];
      }
      let sum=0;
      for(let l=i*4;l<i*4+4;l++) {
        let best=0;
        for(let b=1;b<65;b++) if(all[b]>all[best]) best=b;
        joints[l]=best;weights[l]=all[best];sum+=all[best];all[best]=0;
      }
      for(let l=i*4;l<i*4+4;l++) weights[l]*=.5/sum;
    }
    return {joints,weights};
  }
  return {project,influence};
}

//#GPT: allow for fabric thickness without lifting the sole or pushing the inner thighs together.
export function fitShell(points:Float32Array, region:Region, name:string, outward:Float32Array) {
  for(let j=0;j<points.length;j+=3) {
    const x=points[j],y=points[j+1],z=points[j+2];
    if(name==='bracer_leather') {
      const wrist=clamp((Math.abs(x)-.30)/.048);
      const ease=.03-.083*wrist;
      points[j+1]+=(y-.781)*ease;
      points[j+2]+=(z+.037-.006*wrist)*ease;
      continue;
    }
    if(name==='cuirass_leather') {
      const edge=clamp((Math.abs(x)-.045)/.039);
      const shoulder=edge*clamp((y-.706)/.067);
      points[j]+=x*(.085-.147*shoulder);
      points[j+1]+=Math.max(0,y-.806)*.065;
      points[j+2]+=(z+.024)*(.09+.074*shoulder);
      continue;
    }
    if(region==='foot') {
      const toe=smooth((.108-y)/.059);
      points[j]+=(x-Math.sign(x)*(.137+.28*z))*.13*toe;
      points[j+2]+=(z+.016)*.06*toe;
    }
    if(name==='undercloth_shirt') {
      const hem=smooth((.624-y)/.074);
      const waist=smooth((y-.527)/.035)*smooth((.646-y)/.054);
      const armpit=smooth((y-.646)/.073)*smooth((.816-y)/.051)*smooth((.173-Math.abs(x))/.056);
      points[j]+=x*(.085*hem+.154*armpit+.036*waist);
      points[j+1]-=.012*armpit*smooth((Math.abs(x)-.048)/.043);
      points[j+2]+=(z+.022)*(.13*hem+.13*armpit+.066*waist);
    }
    const nx=outward[j],ny=outward[j+1],nz=outward[j+2];
    const slack=region==='garment' ? .0035 : region==='legs' ? .0045 : .004;
    const gain=slack/Math.max(.45,Math.hypot(nx,ny,nz));
    const medial=region==='legs' ? smooth(Math.abs(x)/.018) : 1;
    points[j]+=nx*gain*medial;
    points[j+1]+=ny*gain*(region==='foot' ? smooth(y/.025) : .6);
    points[j+2]+=nz*gain;
  }
}

//#GPT: keep the covered skin inside closed shoes and sleeves. Use the same
// anatomical mask throughout evolution, so removing an item restores the exact body.
export function lining(pilot:Float32Array,region:Region|'waist') {
  const d=new Float32Array(pilot.length);
  for(let i=0;i<d.length;i+=3) {
    const x=pilot[i],y=pilot[i+1],z=pilot[i+2],a=Math.abs(x);
    if(region==='waist') {
      const belt=smooth((y-.495)/.052);
      d[i]=-x*.205*belt;
      d[i+1]=-.009*belt;
      d[i+2]=(-.022-z)*.226*belt;
    } else if(region==='torso') {
      // Only the cloth underneath a fastened cuirass. Leave the collar and arms free.
      const tucked=smooth((y-.558)/.042)*smooth((.836-y)/.051)*smooth((.157-a)/.059);
      // The thick rear hem overlaps the flared shirt when the spine leans forward.
      const rear=smooth((-.038-z)/.043)*smooth((y-.551)/.048)*smooth((.686-y)/.046);
      d[i]=-x*(.192*tucked+.06*rear);
      d[i+2]=(-.023-z)*(.184*tucked+.16*rear);
    } else if(region==='foot') {
      const toe=smooth((.106-y)/.051);
      d[i]=(.137+.28*z-a)*Math.sign(x)*.53*toe;
      d[i+1]=(.037-y)*.51*toe;
      d[i+2]=(-.014-z)*.26*toe;
    } else if(region==='garment') {
      const sleeve=smooth((a-.084)/.068)*smooth((y-.66)/.08);
      const cover=smooth((y-.497)/.042)*smooth((.334-a)/.058)*smooth((.83+.024*sleeve-y)/.046);
      const arm=smooth((a-.08)/.05)*smooth((.29-a)/.055)*smooth((y-.65)/.04);
      const pit=smooth((.795-y)/.048)*smooth((y-.63)/.063)*smooth((.195-a)/.062);
      d[i]=-x*cover*(.22*(1-sleeve)+.23*pit);
      d[i+1]=(.79-y)*(.38*sleeve+.32*arm)*cover;
      d[i+2]=(-.031-z)*(.27+.18*arm)*cover;
    } else if(region==='legs') {
      const leg=smooth((y-.109)/.055)*smooth((.556-y)/.048);
      const centre=(.126-.121*y)*smooth((.51-y)/.1);
      const hip=smooth((y-.39)/.055)*smooth((.54-y)/.046);
      d[i]=((centre-a)*.18-a*.16*hip)*Math.sign(x)*leg;
      d[i+2]=(-.023-z)*(.18+.26*hip)*leg;
    }
  }
  return d;
}

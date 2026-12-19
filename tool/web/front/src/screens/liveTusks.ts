//#GPT: external canines curve forward through the lip seam before rising or dropping.
// Millimetres in the shared kit. Offset the two rows sideways so their tips can pass.
export function addTusks(upper:boolean, amount:number, start:number, indices:number[],
  add:(x:number,y:number,z:number,shade:number)=>void, ogre=0, inner=false) {
  if (amount<=0) return;
  if (!upper && !inner && ogre>0) {
    addTusks(false, amount, start, indices, (x,y,z,shade)=>{
      const scale=Math.min(1,ogre*2);
      add(Math.sign(x)*10+(x-Math.sign(x)*10)*scale,-6+(y+6)*scale,3+(z-3)*scale,shade);
      start++;
    }, ogre, true);
  }
  const dir=upper?-1:1, steps=14, rings=16;
  const show=Math.min(1,amount*5);
  for (const side of [-1,1]) {
    const first=start;
    for (let j=0;j<=rings;j++) {
      const t=j/rings, bend=1-(1-t)**4;
      const base=inner?10:upper?10:18+ogre*6;
      const sweep=inner?4.5:upper?-2:6+ogre*5.5;
      const x=base+sweep*amount*(1.22*t-.22*t*t);
      const y=dir*(-6+(9+(inner?19:upper?17:20+ogre*12)*amount)*t);
      const z=3-(upper||inner?19:16)*show*bend+amount*t**3*2.5
        +(!upper ? ogre*(-3*bend+(inner?8:17)*t*t) : 0);
      const radius=(inner?3.6:upper?4.6:5.7+ogre*2.7)*(.62+.38*amount)
        *Math.pow(1-t,.46)*(.83+.24*bend)*(.98-.12*t);
      for(let k=0;k<(j===rings?1:steps);k++) {
        const a=k*2*Math.PI/steps;
        add(side*x+radius*Math.cos(a),y,z+radius*(.94+.34*ogre)*Math.sin(a),.04+.88*t);
        start++;
      }
    }
    const at=(j:number,k:number)=>first+j*steps+(j===rings?0:k%steps);
    const tri=(a:number,b:number,c:number)=>upper?indices.push(a,c,b):indices.push(a,b,c);
    for(let j=0;j<rings;j++) for(let k=0;k<steps;k++){
      tri(at(j,k),at(j,k+1),at(j+1,k));
      if(j<rings-1) tri(at(j,k+1),at(j+1,k+1),at(j+1,k));
    }
    for(let k=1;k<steps-1;k++) tri(first,first+k+1,first+k);
  }
}

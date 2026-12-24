import sharp from 'sharp';
import fs from 'node:fs';
import {W,P,raw,src,mr,nrm,mask,dst,dist,clip,byte,registered,gray,selected,before,after,offsets,fine,mid,wide} from './register.mjs';
let n=0,edge=0;
//#GPT: protect the original border texels and tangent basis. Derive only micro-relief from fine detail.
for(let i=0;i<P;i++){
 if(!mask[i])continue;
 if(dist[i]<=4.4){edge++;continue}
 let t=i*3,alpha=clip((dist[i]-4)/16);alpha=alpha*alpha*(3-2*alpha);
 let detail=fine[i]-mid[i],wear=clip((fine[i]-wide[i]-6)/42);
 let steel=clip((mr[t+2]-45)/85);
 let f=alpha*(.76+.15*steel);
 for(let c=0;c<3;c++){
  const m=registered[t+c]+.42*detail;
  dst[t+c]=byte(src[t+c]*(1-f)+m*f);
 }
 let rough=clip(94+(wide[i]-fine[i])*.64-20*wear,54,132);
 mr[t+1]=byte(mr[t+1]+alpha*steel*(rough-mr[t+1]));
 mr[t+2]=byte(mr[t+2]+alpha*steel*(38+35*wear));
 let x=nrm[t]/127.5-1,y=nrm[t+1]/127.5-1,z=nrm[t+2]/127.5-1;
 const high=k=>fine[k]-mid[k];
 x+=alpha*clip((high(i-1)-high(i+1))*.004,-.11,.11);
 y+=alpha*clip((high(i+W)-high(i-W))*.004,-.11,.11);
 let length=Math.hypot(x,y,z)||1;
 for(let [c,val] of [x,y,z].entries())nrm[t+c]=byte(127.5*(1+val/length));
 n++;
}
for(const [file,im] of [['color',dst],['metal',mr],['normal',nrm]])await sharp(im,{raw}).png().toFile(file+'.png');
offsets.sort((x,y)=>x-y);
const result={selected,before:before/selected,after:after/selected,medianOffset:offsets[Math.floor(offsets.length*.5)],p95Offset:offsets[Math.floor(offsets.length*.95)],n,edge};
console.log(result);fs.writeFileSync('report.json',JSON.stringify(result,null,2));

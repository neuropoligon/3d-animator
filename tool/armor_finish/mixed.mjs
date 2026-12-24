import sharp from 'sharp';
import fs from 'node:fs';
import {W,P,raw,src,mr,nrm,mask,dst,dist,clip,byte,registered,gray,selected,before,after,offsets,fine,mid,wide} from './register.mjs';
let n=0,edge=0;
//#GPT: limit generated structure to the largest continuous panels. Transfer material tones across seams.
const lining=new Uint8Array(P),votes=new Float32Array(P);
const rawVotes=fs.readFileSync('votes.bin');
votes.set(new Float32Array(rawVotes.buffer,rawVotes.byteOffset,P));
let seen=new Uint8Array(P),major=new Uint8Array(P),queue=new Int32Array(P),sizes=[];
for(let i=0;i<P;i++){
 if(!mask[i]||seen[i])continue;
 let a=0,b=1;seen[i]=1;queue[0]=i;
 while(a<b){
  let j=queue[a++];for(let k of [j-1,j+1,j-W,j+W]){
   if(!seen[k]&&mask[k]){seen[k]=1;queue[b++]=k;}
  }
 }
 if(b>0.025*P){let sum=0;for(let k=0;k<b;k++)sum+=votes[queue[k]];
 sizes.push([b,sum<0]);for(let k=0;k<b;k++){major[queue[k]]=1;lining[queue[k]]=+(sum<0)}}
}
const graySrc=await gray(src,3);
let classes=[0,0,0],small=0;
for(let i=0;i<P;i++){
 const t=i*3;
 let warm=clip((src[t]-src[t+2]-18)/26);
 let metal=clip((mr[t+2]-42)/98)*(1-warm*.84);
 let leather=warm*(1-.4*metal);
 const linen=lining[i];
 if(mask[i])classes[linen>.5?2:leather>.44?1:0]++;
 let steel=metal*(1-linen);
 let delta=steel*(.33*src[t+1]);
 let base=[src[t]-1.29*delta+leather*4,src[t+1]-.85*delta-leather*4,src[t+2]-.30*delta-leather*6];
 // Preserve luminance structure while limiting blue patches in highly reflective edge fragments.
 const luma=(base[0]+base[1]*2+base[2])*.25;
 const weight=clip(steel*1.35);
 for(let c=0;c<3;c++)dst[t+c]=byte(base[c]*(1-weight)+weight*(luma*.91+[0,0,1.5][c]));
 mr[t+1]=byte(mr[t+1]*(1-.6*steel)+107*.6*steel+linen*clip(194-mr[t+1],0,40));
 mr[t+2]=byte(mr[t+2]+steel*68-leather*20-linen*mr[t+2]*.95);
}
const baseColor=Buffer.from(dst),baseMetal=Buffer.from(mr);
//#GPT: protect the original border texels and tangent basis. Derive only micro-relief from fine detail.
for(let i=0;i<P;i++){
 if(!mask[i])continue;
 if(!major[i]){small++;continue}
 if(dist[i]<=4.4){edge++;continue}
 let t=i*3,alpha=clip((dist[i]-4)/16);alpha=alpha*alpha*(3-2*alpha);
 let detail=fine[i]-mid[i],wear=clip((fine[i]-wide[i]-6)/42);
 let steel=clip((mr[t+2]-45)/105);

 let stud=clip((src[t+1]-graySrc[i]-10)/32);
 let ghost=clip((registered[t]-registered[t+2]-18)/28)*steel*(1-stud);
 alpha*=1-.8*ghost;
 let f=alpha*(.79+.08*steel);
 for(let c=0;c<3;c++){
  const m=registered[t+c]+.42*detail;
  dst[t+c]=byte(baseColor[t+c]*(1-f)+m*f+stud*alpha*[17,6,-13][c]);
 }
 let rough=clip(104+(wide[i]-fine[i])*.54-12*wear,70,145);
 mr[t+1]=byte(mr[t+1]+alpha*steel*(rough-mr[t+1]));
 mr[t+2]=byte(mr[t+2]+alpha*steel*(6+16*wear));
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
let mismatch=0;for(let i=0;i<P;i++){if(!major[i]||dist[i]<=4.4)for(let c=0;c<3;c++)if(dst[3*i+c]!=baseColor[3*i+c]||mr[3*i+c]!=baseMetal[3*i+c])mismatch++}
const result={sizes,classes,small,mismatch,selected,before:before/selected,after:after/selected,medianOffset:offsets[Math.floor(offsets.length*.5)],p95Offset:offsets[Math.floor(offsets.length*.95)],n,edge};
console.log(result);fs.writeFileSync('report.json',JSON.stringify(result,null,2));

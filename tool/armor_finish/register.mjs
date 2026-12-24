// UV registration and PBR baking for a single square atlas.
import sharp from 'sharp';

const W=2048,P=W*W,raw={width:W,height:W,channels:3};
const read=f=>sharp(f).resize(W,W).removeAlpha().raw().toBuffer();
const [src,ai,mr,nrm,mask]=await Promise.all([read('input/color.png'),read('atlas.png'),read('input/metal.png'),read('input/normal.png'),sharp('mask.png').greyscale().raw().toBuffer()]);
const dst=Buffer.from(src),dist=Float32Array.from(mask,x=>x?100:0);
for(let i=W+1;i<P;i++)dist[i]=Math.min(dist[i],1+dist[i-1],1+dist[i-W],1.414+dist[i-W-1],1.414+dist[i-W+1]);
for(let i=P-W-2;i>=0;i--)dist[i]=Math.min(dist[i],1+dist[i+1],1+dist[i+W],1.414+dist[i+W+1],1.414+dist[i+W-1]);
const clip=(x,l=0,h=1)=>Math.min(h,Math.max(l,x)),byte=x=>Math.round(clip(x,0,255));
//#GPT: align broad dark panel boundaries in UV coordinates using confidence-weighted local correlation.
async function gray(im,sigma){
 return sharp(im,{raw}).greyscale().blur(sigma).raw().toBuffer();
}
async function signal(im){
 const [a,b]=await Promise.all([gray(im,2),gray(im,12)]);
 return Float32Array.from(a,(x,i)=>clip((b[i]-x)/11,-.35,1.5));
}
const [a,b]=await Promise.all([signal(src),signal(ai)]);
const stride=32,K=W/stride+1;
let grid=new Float32Array(K*K*3),selected=0,before=0,after=0;
for(let j=1;j<K-1;j++)for(let k=1;k<K-1;k++){
 let i=(j*W+k)*stride,points=[],s=0;
 if(dist[i]<6)continue;
 for(let y=-27;y<=27;y+=3)for(let x=-27;x<=27;x+=3){
  let p=i+y*W+x;
  if(dist[p]>12){points.push(p);s+=a[p]**2;}
 }
 if(s<3)continue;
 function score(x,y){
  let sa=0,sb=0;
  for(let p of points){let f=b[p+x+y*W];sa+=a[p]*f;sb+=f*f}
  return sa/Math.sqrt(s*(sb+.0001))-.00085*(x*x+y*y)
 }
 let dx=0,dy=0,start=score(0,0),best=start;
 for(let step of [3,1]){
  const cx=dx,cy=dy,r=step===3?12:2;
  for(let y=cy-r;y<=cy+r;y+=step)for(let x=cx-r;x<=cx+r;x+=step){
   let val=score(x,y);if(val>best){best=val;dx=x;dy=y}
  }
 }
 if(best<.4)continue;
 let t=(j*K+k)*3;
 grid.set([dx,dy,best*best],t);selected++;before+=start;after+=best;
}
for(let z=0;z<6;z++){
 let tmp=grid.slice();
 for(let i=K+1;i<K*K-K-1;i++){
  let h=0,x=0,y=0;
  for(let off of [-K-1,-K,-K+1,-1,0,1,K-1,K,K+1]){
   let t=(i+off)*3,w=grid[t+2]*(off===0?8:1);
   h+=w;x+=w*grid[t];y+=w*grid[t+1];
  }
  tmp.set([x/(h+.001),y/(h+.001),Math.max(grid[i*3+2],h/23)],i*3);
 }
 grid=tmp;
}
function sample(im,i,f,g,c,step){
 return (im[i*step+c]*(1-f)+im[(i+1)*step+c]*f)*(1-g)+(im[(i+W)*step+c]*(1-f)+im[(i+W+1)*step+c]*f)*g;
}
let registered=Buffer.alloc(src.length),offsets=[];
for(let i=0;i<P;i++){
 let x=i%W,y=(i-x)/W,u=x/stride,v=y/stride,t=(Math.floor(v)*K+Math.floor(u))*3;
 let dx=0,dy=0;
 for(let o of [0,1,K,K+1]){
  let w=(o>=K?v%1:1-v%1)*(o%K?u%1:1-u%1);
  dx+=grid[t+o*3]*w;dy+=grid[t+o*3+1]*w;
 }
 if(mask[i])offsets.push(Math.hypot(dx,dy));
 x=clip(x+dx,0,W-1.001);y=clip(y+dy,0,W-1.001);
 let p=Math.floor(y)*W+Math.floor(x);
 for(let c=0;c<3;c++)registered[i*3+c]=byte(sample(ai,p,x%1,y%1,c,3));
}
const [fine,mid,wide]=await Promise.all([gray(registered,.6),gray(registered,2),gray(registered,11)]);

export {W,P,raw,src,mr,nrm,mask,dst,dist,clip,byte,registered,gray,selected,before,after,offsets,fine,mid,wide};

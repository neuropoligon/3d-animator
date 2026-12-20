const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../web/adapters/mail_drape.js');

//#GPT: Distinct cuts keep their own weights while both surfaces use the same normalized result.
test('drape smooths bends, keeps pins and cannot bridge a slit',async()=>{
  const {Vector3}=await import('../web/front/node_modules/three/build/three.module.js');
  const grid=Array.from({length:5},(_,i)=>Array.from({length:14},(_,j)=>({
    p:new Vector3(j,i,j===4?1:0),free:i===0?0:1,edge:i===4,gap:0,
    w:[[j,0,0,0],[1,0,0,0]],blocked:()=>j===3
  })));
  SF3DMail.relax(grid,false,p=>({d:p.z,n:new Vector3(0,0,1)}),.5);
  assert.equal(grid[0][4].p.z,1);
  assert.ok(grid[2][4].p.z<1&&grid[2][4].p.z>=.5);
  assert.equal(grid[2][3].p.z,0);
  assert.ok(!grid[2][0].w[0].includes(13));
  for(const q of grid.flat())assert.ok(Math.abs(q.w[1].reduce((a,b)=>a+b)-1)<1e-6);
});
test('coif seam repeats by whole tiles on rows of unequal circumference',()=>{
  const uv=Array.from({length:9},(_,j)=>[[(j-4)*.68,0],[(j-4)*1.12,1]]);
  SF3DMail.alignUV(uv,[[{y:0},{y:0}]],0,1);
  for(let i=0;i<2;i++){
    const span=uv.at(-1)[i][0]-uv[0][i][0];
    assert.ok(Number.isInteger(span)&&span>0);
    assert.equal(uv[0][0][0],uv[0][1][0]);
  }
});

//#GPT: Both generators must retain the selected length at centre back and clear the arm roots.
test('rear mantle arc broadens the blade area and preserves front, sides and seam',()=>{
  const html=require('node:fs').readFileSync(require('node:path').join(__dirname,'../armour_gen_editor.html'),'utf8');
  const start=html.indexOf('function mantleDrop(');
  const drop=Function(html.slice(start,html.indexOf('\n}',start)+2)+';return mantleDrop')();
  assert.equal(drop(Math.PI,3),3);
  assert.equal(drop(0,3),3);
  assert.equal(drop(Math.PI*.75,0),0);
  assert.ok(drop(Math.PI/2,3)<1e-12);
  for(let i=0;i<=90;i++){
    const a=i*Math.PI/180;
    assert.ok(Math.abs(drop(a,1)-Math.cos(a)**2)<1e-10);
    assert.ok(Math.abs(drop(Math.PI-a,1)-drop(Math.PI+a,1))<1e-10);
    assert.ok(drop(Math.PI-a,1)<=1);
  }
  assert.ok(drop(.75*Math.PI,1)>.6);
  assert.match(html,/sN \+ cape \+ mantleDrop\(th, point\)/);
  assert.match(html,/len \+ mantleDrop\(ths\[j\], pt\)/);
});

//#GPT: A lowered arm can occlude a thigh or sit outside both legs.
test('mail waist and skirt rays ignore fingers and forearms but keep thighs', async()=>{
  const {Vector3}=await import('../web/front/node_modules/three/build/three.module.js');
  const html=require('node:fs').readFileSync(require('node:path').join(__dirname,'../armour_gen_editor.html'),'utf8');
  const start=html.indexOf('function mailLowerRay(');
  const factory=Function('boneNames','bodyPart','vBone','vW','bodyGeo','castOn','castAll',
    html.slice(start,html.indexOf('\n}',start)+2)+';return mailLowerRay');
  const parts=['hand','forearm','thigh','torso'];
  const hit=(id,distance)=>({face:{a:id*3,b:id*3+1,c:id*3+2},distance});
  let hits=[hit(0,2),hit(1,3),hit(2,7),hit(3,8)];
  const ray=factory(parts,x=>x,parts.flatMap((_,i)=>Array(12).fill(i)),
    Array.from({length:12},()=>[1,0,0,0]).flat(),{},()=>hits[0],()=>hits)(
      {axis:()=>new Vector3(),out:()=>new Vector3(1,0,0)},10);
  assert.equal(ray(0,0),3);
  hits=hits.slice(0,2);
  assert.equal(ray(0,0),0);
  hits=[hit(3,6)];
  assert.equal(ray(0,0),4);
  hits=[];
  assert.equal(ray(0,0),0);
});

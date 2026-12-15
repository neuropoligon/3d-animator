const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const T = require(require.resolve('three',{paths:[path.join(__dirname,'../web/front')]}));
const source=fs.readFileSync(path.join(__dirname,'../armour_gen_editor.html'),'utf8');
function fn(name) {
  const start=source.indexOf('function '+name+'(');
  assert.notEqual(start,-1);
  return source.slice(start,source.indexOf('\n}',start)+2);
}
for (const sign of [-1,1]) test('empty hand reaches without wrist inversion, side '+sign,()=>{
  const V=T.Vector3, side=sign>0?'L':'R';
  const base=new T.Group(), arm=new T.Bone(), fore=new T.Bone(), hand=new T.Bone();
  base.add(arm);arm.add(fore);fore.add(hand);
  fore.position.x=sign*.28;hand.position.x=sign*.24;
  base.updateMatrixWorld(true);
  const PB={['arm_'+side]:arm,['forearm_'+side]:fore,['hand_'+side]:hand};
  const joint=name=>PB[name].getWorldPosition(new V());
  const rest=hand.quaternion.clone();
  const run=new Function('THREE','Q','PB','joint','REST','UP','FRONT','palmOf',
    [fn('turn'),fn('aimWorld'),fn('previewArm'),'return previewArm;'].join('\n'))(
      T,T.Quaternion,PB,joint,new Map([[hand,rest]]),new V(0,1,0),new V(0,0,1),
      ()=>({across:new V(0,1,0).applyQuaternion(hand.getWorldQuaternion(new T.Quaternion()))}));
  const target=new V(-sign*.12,.10,.32);
  run(side,target,new V(sign,0,0),new V(0,-1,.1));
  assert.ok(joint('hand_'+side).distanceTo(target)<1e-6);
  assert.ok(hand.quaternion.angleTo(rest)<=T.MathUtils.degToRad(20.001));
  assert.ok(joint('forearm_'+side).y<target.y);
});

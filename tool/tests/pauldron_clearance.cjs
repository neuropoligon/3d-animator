// Run node --test tool/tests/pauldron_clearance.cjs after installing web/front dependencies.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const T = require(require.resolve('three', { paths: [path.join(__dirname, '../web/front')] }));
const html = fs.readFileSync(path.join(__dirname, '../landmark_editor.html'), 'utf8');
const code = html.slice(html.indexOf('function capClearanceSpec('), html.indexOf('function wearDraw()'));

//#GPT: exercise the editor geometry on mirrored arms, including the cached and legacy paths.
function fixture(length, side) {
  const geo = new T.BufferGeometry();
  const x = [-.1, 0, .3, .5, .8, 1, 1.2];
  geo.setAttribute('position', new T.Float32BufferAttribute(x.flatMap(t => [t, .12, .05]), 3));
  const wear = { elbowGuard: true, parts: [{ geo }] };
  const sign = side === 'L' ? 1 : -1;
  const c = { side, M: new T.Matrix4().makeScale(sign * length, length, length).setPosition(.2, .4, .1) };
  const joint = key => key === 'arm' ? [.2, .4, .1] : [.2 + sign * length, .4, .1];
  const preview = Function('wear', '$', 'jointAt', 'V', 'V3', 'limbOf', 'wearGapDist', code + ';return capClearancePreview')(
    wear, () => ({ value: 'pauldron' }), joint, a => new T.Vector3(...a), T.Vector3, () => ({r: length*.07}), () => 0);
  return { c, wear, preview, geo, x };
}

for (const side of ['L','R']) test('shoulder and elbow clearance ' + side, () => {
  for (const length of [.08, .135, .37]) {
    const { c, wear, preview, geo, x } = fixture(length, side);
    const result = preview(c);
    assert.equal(preview(c), result);
    const p = result[0].attributes.position;
    for (let i=0; i<x.length; i++) {
      if (i) assert.ok(p.getX(i) > p.getX(i-1));
      if (i<3) assert.equal(p.getX(i), geo.attributes.position.getX(i));
      assert.equal(p.getY(i), geo.attributes.position.getY(i));
      assert.equal(p.getZ(i), geo.attributes.position.getZ(i));
    }
    assert.ok(Math.abs(p.getX(x.length-1)-.88)<1e-6);
    wear.fitWidth = true;
    const narrow = preview(c)[0].attributes.position;
    assert.equal(narrow.getY(1), p.getY(1));
    assert.ok(narrow.getY(6) < p.getY(6) && narrow.getY(6) >= .819*p.getY(6));
    assert.equal(narrow.getX(6), p.getX(6));
    wear.elbowGuard = false;
    assert.equal(preview(c)[0].attributes.position.getX(6),geo.attributes.position.getX(6));
    wear.fitWidth = false;
    assert.equal(preview(c), null);
    wear.elbowGuard = true;
    c.M.scale(new T.Vector3(.5,1,1));
    assert.equal(preview(c), null);
  }
});

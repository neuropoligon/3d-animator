// Run with node --test tool/tests/mail_opening.cjs
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

//#GPT: exercise the editor's actual profile on mesh columns between ray samples.
function profile(heights, limits) {
  const page = fs.readFileSync(path.join(__dirname, '../armour_gen_editor.html'), 'utf8');
  const start = page.indexOf('const soft = blur([armTop]');
  const stop = page.indexOf('const r = (t, a)', start);
  assert.ok(start > 0 && stop > start);
  const at1 = page.slice(page.lastIndexOf('const at1 = ', start)).split('\n')[0];
  const build = new Function('armTop', 'HI', 'blur', 'D', 'NA', 'TAU', 'tPit',
    at1 + '\n' + page.slice(start, stop) + '\nreturn [capLoM, pitHiM]');
  // Input samples are already smoothed. Unit period simplifies fractional sampling.
  return build(heights, limits, rows => rows, deg => deg*Math.PI/180, heights.length, 1, 1);
}

test('mail rims close together on both sides, including off-grid samples', () => {
  const [cap, pit] = profile([0, .03, .15, .55, 1, .34, .11, .01], Array(8).fill(2));
  for (let i = -500; i <= 500; i++) {
    const a = i/500;
    assert.ok(cap(a) === 0 ? pit(a) === 1 : cap(a) >= .2 && pit(a) <= .972);
  }
  assert.equal(cap(.5), 1);
  assert.equal(pit(.5), .86);
  assert.equal(cap(0), 0);
});

test('missing arm hits close the seam and a low neckline limits the upper cut', () => {
  const [cap, pit] = profile([0,0], [1,1]);
  assert.equal(cap(.1), 0);
  assert.equal(pit(.1), 1);
  const [low] = profile([1,1], [.4,.4]);
  assert.ok(Math.abs(low(.21) - (.4 - 8*Math.PI/180)) < 1e-8);
});

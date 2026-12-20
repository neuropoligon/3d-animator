// //#GPT: One rise with two open leg sockets. Both inseams start on the same
// saddle. Keep UV chart cuts but share positions and weights at their edges.
function trouserPattern(acc, seat, p) {
  // //#GPT: The inner skin has reversed winding. Start it at the
  // corresponding outer corner so both sides use the same diagonal.
  const panels = [];
  const sheet = (rows, cols, ...args) => {
    panels.push({ start: acc.v.length/3, rows: rows.length, cols: cols.length, waist: !panels.length });
    const first = acc.f.length;
    solid(acc, rows, cols, true, ...args);
    const end = first + (rows.length-1)*(cols.length-1);
    for (let i=first; i<end; ++i) {
      const q = acc.f[i];
      q.unshift(q.pop());
    }
  };
  const N = 32, bridge = 16, count = N + bridge;
  const front = garbFront(seat.limb), R = seat.R;
  const split = Math.min(seat.tb - .05, seat.ta + .095);
  const hip = boneNames.indexOf(PB.hips.name);
  const sides = ['L', 'R'];
  const thigh = sides.map(s => boneNames.indexOf(PB['upleg_' + s].name));
  const across = joint('upleg_L').sub(joint('upleg_R')).normalize();
  const centre = seat.limb.axis(split);
  const angle = j => front + TAU * ((j + 2*N) % (2*N)) / (2*N);
  const at = (t, j, s) => pt(seat, t, angle(j), seat.r(t, angle(j)) + s * seat.thick);
  const crotch = seat.limb.axis(seat.ta - .03).y - Math.max(seat.thick, .06 * R);
  const seam = (j, s) => {
    const t = (j - N) / bridge;
    const a = at(split, N, s), b = at(split, 0, s);
    const v = a.clone().lerp(b, t);
    v.y += (crotch - s * seat.thick - v.y) * Math.sin(Math.PI * t);
    return v;
  };
  const top = (side, j, s) => j <= N ? at(split, side*j, s) : seam(j, s);
  // //#GPT: Use a common continuous weight field on both sides of the
  // cut. Sampling the nearest body triangle independently split the seam.
  const span = joint('upleg_L').distanceTo(joint('upleg_R'));
  const origin = joint('hips');
  const loose = smooth(.32,.70,p.loose ?? 0);
  // //#GPT: Reserve room on the inside of wide legs below the fork,
  // leaving the common seam fixed during a stride.
  const easeInside = v => {
    const x = v.clone().sub(origin).dot(across)/span;
    const gain = smooth(0,.015,Math.abs(x))*(1-smooth(.06,.46,Math.abs(x)))
      *smooth(.31,.79,(origin.y-v.y)/span);
    return v.addScaledVector(across,Math.sign(x)*gain*span*.10*loose);
  };
  const stiffness = THREE.MathUtils.clamp((p.rigidity ?? .1) - .1, -.1, .9);
  const legs = sides.map(key => {
    const a = joint('upleg_'+key), b = joint('leg_'+key);
    return { top: a.y, knee: b.y, length: a.distanceTo(b), shin: boneNames.indexOf(PB['leg_'+key].name) };
  });
  const weights = (v, surface) => {
    const dx = v.clone().sub(origin).dot(across)/span;
    const { top, knee, length, shin } = legs[dx >= 0 ? 0 : 1];
    // On wide legs the outer face reaches further across the stride.
    // Share knee flex, but interpolate thigh influence at the actual surface.
    const delta = surface.clone().sub(v).dot(across)/span;
    const left = smooth(-.33,.33,dx + loose*delta);
    const base = 1-smooth(knee-.80*length,knee+.80*length,v.y);
    const wide = 1-smooth(knee-1.12*length,knee+1.12*length,v.y);
    const bend = base + (wide-base)*loose*smooth(.42,.85,(top-v.y)/length);
    const rise = 1-smooth(top-.76*length,top+.43*length,v.y);
    const saddle = smooth(top-.62*length,top-.10*length,v.y)*(1-smooth(.01,.26,Math.abs(dx)));
    const leg = THREE.MathUtils.clamp(rise*(1-.28*saddle) + stiffness*rise*(1-rise),0,1);
    return [[hip, ...thigh, shin], [1-leg, leg*(1-bend)*left, leg*(1-bend)*(1-left),leg*bend]];
  };
  prepShell(seat);
  seat.outer = (t,a) => seat.r(t,a)+seat.thick;
  const rows = lin(split,seat.tb,12), cols = lin(0,N*2,N*2+1);
  // Assign final influences after relaxing the fork, in the same frame on both layers.
  sheet(rows,cols,(i,j,s) => at(rows[i],j,s),PLATE,'plate',
    (i,j) => seat.uv(rows[i],front+Math.PI*j/N),() => -1,null,{a:false});

  // //#GPT: Ease the two halves into the measured thigh sections below the fork.
  return (leg, key) => {
    prepShell(leg);
    // //#GPT: Ease the ankle opening over the moving instep. A short
    // breeches cuff stays on its original profile.
    const ankle = smooth(.86,.99,leg.tb);
    const room = t => ankle*leg.R*.145*smooth(leg.tb-.125,leg.tb-.025,t);
    leg.outer = (t,a) => leg.r(t,a)+room(t)+leg.thick;
    leg.bindBand = first => {
      for (let id=first; id<acc.v.length/3; id++) {
        const v = new V3().fromArray(acc.v,3*id);
        const [indices, values] = weights(v,v);
        for (let k=0;k<4;k++) {
          acc.bi[4*id+k] = indices[k];
          acc.bw[4*id+k] = values[k];
        }
      }
    };
    const sign = key === 'L' ? 1 : -1, limb = leg.limb;
    const start = garbFront(limb);
    const index = k => (sign > 0 ? count-k : k) % count;
    const theta = j => start - sign*TAU*(j-4)/count;
    const fork = (limb.a.y-crotch)/Math.max(.001,-limb.u.y*limb.len);
    const join = Math.min(leg.tb*.84, Math.max(.19, fork+.095));
    const ts = [...lin(0,join,12).slice(0,-1), ...lin(join,leg.tb,36)];
    const sample = (i,j,s) => {
      if (!i) return top(sign,j,s);
      if (i < 11) return top(sign,j,s).lerp(sample(11,j,s),ts[i]/join);
      const t = ts[i], a = theta(j);
      // Wider folds taper into the gathering above a fitted cuff.
      const distance = (leg.tb-t)*limb.len/leg.R;
      const gather = p.cuffs ? smooth(.10,.42,distance)*(1-smooth(.48,1.45,distance)) : 0;
      const ridge = .5+.5*Math.cos(7*a + .7*Math.sin(5*distance+(p.seed ?? 0)));
      const fullness = gather*leg.R*(p.folds ?? 0)*(.06+.19*(p.loose ?? 0))*ridge;
      const ease = leg.R*(.055+.065*p.loose)*smooth(.12,.48,distance)*(1-smooth(.40,.58,t));
      const r = leg.r(t,a) + room(t) + ease + fullness + s*leg.thick;
      const v = pt(leg,t,a,r);
      const d = sign*v.clone().sub(centre).dot(across);
      const clearance = (.015*R+(1-s)*leg.thick);
      if (d < clearance) v.addScaledVector(across,sign*(clearance-d));
      return v;
    };
    sheet(ts,lin(0,count,count+1),(i,k,s) => sample(i,index(k),s),PLATE,'plate',
      (i,k) => leg.uv(ts[i],start+TAU*k/count),() => -1,null,{a:false});
    if (panels.length === 3) {
      relaxTrouserFork(acc, panels);
      // //#GPT: Keep vertex indices so the bake sees the final, edited cut.
      acc.trouserRims = panels.map(({start, rows, cols}) => {
        const last = start + (rows-1)*cols;
        return Array.from({length:cols-1},(_,j) => last+j);
      });
      for (const {start: offset, rows: height, cols: width} of panels) {
        if (loose) for (let k=offset; k<offset+2*height*width; ++k) {
          easeInside(new V3().fromArray(acc.v,3*k)).toArray(acc.v,3*k);
        }
        const size = height*width;
        for (let i=0; i<size; i++) {
          const base = new V3().fromArray(acc.v,3*(offset+i));
          for (const id of [offset+i, offset+i+size]) {
            const [indices, values] = weights(base,new V3().fromArray(acc.v,3*id));
            for (let k=0;k<4;k++) {
              acc.bi[4*id+k] = indices[k];
              acc.bw[4*id+k] = values[k];
            }
          }
        }
      }
    }
  };
}

// //#GPT: Relax only the fork and the upper thigh transition. Average UV
// duplicates together, and never connect the two layers through the hems.
function relaxTrouserFork(acc, panels) {
  const keys = new Map(), nodes = [], links = [];
  for (const {start, rows, cols, waist} of panels) {
    for (let layer = 0; layer < 2; layer++) {
      const grid = [];
      const end = waist ? rows : Math.min(rows,18);
      for (let i=0; i<end; ++i) {
        const row = [];
        for (let j=0; j<cols; ++j) {
          const id = start + (layer*rows+i)*cols+j;
          const pos = new V3().fromArray(acc.v,3*id);
          const key = layer + ':' + pos.toArray().map(x=>Math.round(x*1e7)).join(',');
          if (!keys.has(key)) {
            const node = { pos, ids: [], near: new Set(), fade: 1-smooth(waist?2:11,end-1,i) };
            keys.set(key,node); nodes.push(node);
          }
          const n = keys.get(key);
          n.ids.push(id); row.push(n);
          if (j) links.push([n,row[j-1]]);
          if (i) links.push([n,grid[i-1][j]]);
        }
        grid.push(row);
      }
    }
  }
  for (const [a,b] of links) { a.near.add(b); b.near.add(a); }
  for (let pass=0; pass<6; pass++) {
    for (const n of nodes) {
      const avg = new V3();
      for (const other of n.near) avg.add(other.pos);
      n.next = n.pos.clone().lerp(avg.divideScalar(n.near.size),.52*n.fade);
    }
    for (const n of nodes) n.pos = n.next;
  }
  for (const n of nodes) for (const id of n.ids) n.pos.toArray(acc.v,3*id);
}

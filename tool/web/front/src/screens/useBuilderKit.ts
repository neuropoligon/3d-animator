import { useMemo, useState } from 'react';
import { PARTS0, type Parts } from './PartFields';
import { makeArch } from './liveTeeth';
import { eyeMap } from './liveEyes';
import type { Edit } from './insertKit';

const initial = { ...PARTS0, iris: '#90753f', yellow: 0, crooked: 0 };
const defaults: Edit = { params: initial, eyes: false, teeth: false };
const keys = Object.keys(initial) as (keyof Parts)[];
const eyeKeys = new Set(['iris','pupil','slit','sclera','veins','eye_style','iris_size']);

//#GPT: update only the edited part, keeping all procedural settings local until export.
export function useBuilderKit(ogre=0) {
  const [edit, setEdit] = useState(defaults);
  const q = edit.params;
  const invalid = !/^#[a-f0-9]{6}$/i.test(q.iris) ||
    !/^(?:[UL]?[1-8](?:,[UL]?[1-8])*)?$/i.test(q.missing.replace(/ /g, ''));
  const eyes = useMemo(() => edit.eyes && !invalid ? eyeMap(q) : undefined,
    [edit.eyes,invalid,q.iris,q.slit,q.eye_style,q.iris_size,q.pupil,q.sclera,q.veins]);
  const teeth = useMemo(() => edit.teeth && !invalid ? {
    Teeth_Upper:makeArch(q,true), Teeth_Lower:makeArch(q,false,ogre/100)
  } : undefined,[edit.teeth,invalid,ogre,q.seed,q.per_side,q.missing,q.missing_rand,q.crooked,q.yellow,q.fangs,q.canines,q.upperTusks,q.lowerTusks,q.t_height,q.t_volume]);
  const kit = useMemo(() => eyes || teeth ? {eyes,teeth} : undefined,[eyes,teeth]);
  function update(patch: Partial<Parts>) {
    setEdit(prev => {
      const params = { ...prev.params, ...patch };
      const changed = keys.filter(k => params[k] !== initial[k]);
      return { params, eyes: changed.some(k => eyeKeys.has(k)), teeth: changed.some(k => !eyeKeys.has(k)) };
    });
  }
  function reset(group?: 'eyes' | 'teeth') {
    if (!group) { setEdit(defaults); return; }
    update(Object.fromEntries(keys.filter(k => eyeKeys.has(k) === (group === 'eyes')).map(k => [k, initial[k]])));
  }
  return { params: q, kit, update, reset, invalid };
}

export type BuilderKit = ReturnType<typeof useBuilderKit>;

import { Button, SimpleGrid } from '@mantine/core';
import { useT } from '../i18n';

type Physique = {lean:number; full:number; muscle:number};
const presets: [string,Physique][] = [
  ['lean', {lean:100, full:0, muscle:0}],
  ['normal', {lean:0, full:0, muscle:0}],
  ['athletic', {lean:0, full:0, muscle:50}],
  ['builder', {lean:0, full:0, muscle:100}],
  ['full', {lean:0, full:100, muscle:0}],
  ['strong', {lean:0, full:100, muscle:100}],
];

//#GPT: interpolate between sculpted endpoints, with the original body taking the unused weight.
export function humanWeights({ lean, full, muscle }: Physique) {
  const middle = 1 - lean - full;
  return {
    lean:lean*(1-muscle), wiry:lean*muscle,
    athletic:middle*(1-Math.abs(2*muscle-1)), muscle:middle*Math.max(0,2*muscle-1),
    full:full*(1-muscle), strong:full*muscle,
  };
}

//#GPT: presets populate the same editable sliders, with no second source of truth.
export function HumanPresets({values,choose}:{values:Physique; choose:(p:Physique)=>void}) {
  const t = useT();
  return <SimpleGrid cols={2} spacing={6} verticalSpacing={6}>
    {presets.map(([name,p])=>{
      const active = p.lean===values.lean && p.full===values.full && p.muscle===values.muscle;
      return <Button key={name} size="xs" px={4} variant={active?'filled':'default'}
        aria-pressed={active} onClick={()=>choose(p)} h={40}
        styles={{label:{whiteSpace:'normal',lineHeight:1.2}}}>{t('web.human_'+name)}</Button>;
    })}
  </SimpleGrid>;
}

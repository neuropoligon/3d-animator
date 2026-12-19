import { Button, Group, SimpleGrid, Slider, Stack, Text } from '@mantine/core';
import { reachPresets, type ReachKey } from '../components/longArms';
import { bases } from '../components/fantasyProportions';
import { useT } from '../i18n';
import { defaults, fields, limits, maxHeight, type Proportions } from '../components/humanProportions';

//#GPT: the chitin fit belongs to the goblin topology only.
export function HumanProportions({value,change,choose}:{value:Proportions; change:(p:Proportions)=>void; choose?:(key:ReachKey)=>void}) {
  const t=useT();
  const rest=value.species ? bases[value.species] : defaults;
  return <Stack gap="sm">
    {value.species && <Stack gap={6}>
      {(['longArms','giant','chitin'] as const).filter(k=>k!=='chitin'||choose).map(field=><Stack key={field} gap={6}>
        <Group justify="space-between">
          <Text size="sm" fw={600}>{t('web.prop_'+field)}</Text>
          <Text size="sm" ff="monospace">{value[field]??0}%</Text>
        </Group>
        <Slider thumbLabel={t('web.prop_'+field)} min={0} max={100} value={value[field]??0}
          onChange={next=>change({...value,[field]:next})} label={null} />
      </Stack>)}
      {choose && <>
        <SimpleGrid cols={2} spacing={6}>
          {(Object.keys(reachPresets) as ReachKey[]).map(key=>
            <Button key={key} px={3} size="xs" variant="light" onClick={()=>choose(key)}>
              {t('web.prop_'+key)}
            </Button>)}
        </SimpleGrid>
        <Text size="xs" c="dimmed">{t('web.prop_longHint')}</Text>
      </>}
    </Stack>}
    {fields.map(k=>{
      const label=t('web.prop_'+k);
      const n=value[k];
      return <div key={k}>
        <Group justify="space-between" mb="xs">
          <Text size="sm">{label}</Text>
          <Text size="sm" ff="monospace">{k==='height'?t('web.prop_cm',n):((n>0?'+':'')+n+'%')}</Text>
        </Group>
        <Slider min={rest[k]-limits[k]} max={k==='height'?(value.species?300:maxHeight):rest[k]+limits[k]} value={n} thumbLabel={label}
          label={null} onChange={next=>change({...value,[k]:next})}
          marks={[{value:rest[k]}]} onDoubleClick={()=>change({...value,[k]:rest[k]})} />
        {k==='height' && <Text size="xs" c="dimmed" mt="xs">{t('web.prop_growth_hint')}</Text>}
      </div>;
    })}
    <Button size="xs" variant="default" onClick={()=>change(rest)}>{t('web.prop_reset')}</Button>
  </Stack>;
}

import { Group, UnstyledButton, Tooltip, Slider, Stack, Text } from '@mantine/core';
import { useT } from '../i18n';
import { earAmounts, traits } from './faceTraits';
import type { Face } from './faceShape';

const contours = [
  'M21 13C17 3 6 6 7 14S14 23 19 25',
  'M21 14Q20 9 5 7Q5 21 19 25',
  'M21 14Q15 11 11 4Q3 14 10 20L19 25',
  'M21 14Q12 10 12 1Q4 19 19 25',
  'M22 14Q15 7 2 9Q9 12 10 18L19 25',
  'M23 15Q19 9 1 11L19 25',
  'M22 14Q13 11 6 2Q7 17 12 21L19 25',
];

//#GPT: keep the original model at 100%, with a linked slider and separate per-feature overrides.
export default function TraitControls({ face, change }: {face: Face; change: (face: Face) => void}) {
  const t = useT();
  const linked = face.ears === face.nose && !face.earStyle;
  const amount = 100 - Math.round((face.ears + face.nose)/2);
  const title = t('web.trait_link');
  return <Stack gap="sm">
    <div>
      <Group justify="space-between" mb={5}>
        <Text size="sm" fw={600}>{title}</Text>
        <Text size="xs">{linked ? amount + '%' : t('web.trait_custom')}</Text>
      </Group>
      <Slider thumbLabel={title} value={amount} label={null}
        onChange={v => change({ ...face, ears: 100-v, nose: 100-v, earStyle: 0 })} />
      <Group justify="space-between" mt={4}>
        <Text size="xs" c="dimmed">{t('web.trait_human')}</Text>
        <Text size="xs" c="dimmed">{t('web.trait_goblin')}</Text>
      </Group>
    </div>
    <div>
      <Group justify="space-between" mb={4}>
        <Text size="sm">{t('web.trait_styles')}</Text>
        <UnstyledButton onClick={() => change({ ...face, earStyle: 0, ears: 0, earSize: 0, earAngle: 0 })}>
          <Text size="xs" c="dimmed">{t('web.trait_reset')}</Text>
        </UnstyledButton>
      </Group>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7,1fr)', gap: 3 }}>
        {contours.map((d,i) => {
          const id = i+1, active = face.earStyle === id;
          const name = t('web.trait_style'+id);
          return <Tooltip key={id} label={name}>
            <UnstyledButton aria-label={name} aria-pressed={active}
              style={{ textAlign:'center', borderRadius:4, padding:2, color:active?'var(--mantine-color-ember-4)':undefined,
                background:active?'rgba(234,128,50,.17)':'rgba(128,128,128,.1)' }}
              onClick={() => change({ ...face, earStyle:id, ears:earAmounts[id], earSize:0, earAngle:0 })}>
              <svg width="25" height="27" viewBox="0 0 25 27" aria-hidden="true" style={{display:'block',margin:'auto'}}>
                <path d={d+' M19 16Q12 11 14 17L18 21Q14 19 17 17'} stroke="currentColor"
                  strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" fill="none" />
              </svg>
              <Text size="xs">{id}</Text>
            </UnstyledButton>
          </Tooltip>;
        })}
      </div>
    </div>
    {(['ears','earSize','earAngle','nose','noseWidth','noseTip'] as (keyof typeof traits)[]).map(key => {
      const blend = key === 'ears' || key === 'nose';
      const label = t('web.trait_' + key);
      const value = blend ? 100 - face[key] : face[key];
      return <div key={key}>
        <Group justify="space-between" mb={4}>
          <Text size="sm" fw={blend ? 600 : 400}>{label}</Text>
          <Text ff="monospace" size="xs">{value}%</Text>
        </Group>
        <Slider min={blend ? 0 : -100} max={100} thumbLabel={label} value={value}
          onChange={v => change({ ...face, ...(key === 'ears' ? { earStyle: 0 } : {}), [key]: blend ? 100-v : v })} label={null} />
      </div>;
    })}
  </Stack>;
}

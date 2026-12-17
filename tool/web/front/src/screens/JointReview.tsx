import { Group, Stack, Text } from '@mantine/core';
import { useT } from '../i18n';

const states = ['crossing','review','covered','clear'] as const;
type State = typeof states[number];
const colors = { crossing:'orange.4',review:'yellow.5',covered:'teal.4',clear:'dimmed' };
export interface JointReport {
  outer: string; inner: string; persistent: boolean;
  poses: {clip:string; frame:number; status:State}[];
  counts: Partial<Record<State,number>>;
}

//#GPT: Count poses once, regardless of how many cameras saw the same seam.
export default function JointReview({rows}:{rows:JointReport[]}) {
  const t = useT();
  return <details>
    <summary>{t('web.joint_title',rows.length)}</summary>
    <Stack gap="sm" mt="xs">
      <Text size="xs" c="dimmed">{t('web.joint_help')}</Text>
      {rows.map(row=><Stack key={JSON.stringify([row.outer,row.inner])} gap={3}>
        <Text fw={600} size="sm">{row.outer} · {row.inner}</Text>
        <Group gap="xs">
          {states.map(state=>row.counts[state] ?
            <Text key={state} size="xs" c={colors[state]}>
              {t('web.joint_'+state)} · {row.counts[state]}
            </Text> : null)}
        </Group>
        {row.persistent && <Text size="xs" c="yellow.5">{t('web.joint_repeat')}</Text>}
        {states.slice(0,2).map(state=>row.counts[state] ?
          <details key={state}><summary>{t('web.joint_'+state)}</summary>
            <Text size="xs">{row.poses.filter(p=>p.status===state).map(p=>p.clip+' #'+p.frame).join(', ')}</Text>
          </details> : null)}
      </Stack>)}
    </Stack>
  </details>;
}

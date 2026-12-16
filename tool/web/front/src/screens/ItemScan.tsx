import { useState } from 'react';
import { Button, Group, Modal, MultiSelect, Stack, Text } from '@mantine/core';
import { useT } from '../i18n';
import type { MadeRow } from './EquipSteps';
import LayerScan from './LayerScan';
import { useFitJobs, validFit } from './fitJobs';

//#GPT: Keep the edited item pinned. A diagnostic selection never changes the saved outfit or the draft.
export default function ItemScan({ rigged, rows, item, reload }: {
  rigged: string; rows: MadeRow[]; item: string; reload: () => void;
}) {
  const t = useT();
  const [opened, show] = useState(false);
  const [others, setOthers] = useState<string[]>([]);
  const { scan, pending, exporting, scanning } = useFitJobs(rigged);
  const current = rows.find(r => r.item === item);
  if (!current || current.layer == null) return null;
  const options = rows.filter(r => r.item !== item && r.layer != null);
  const included = options.filter(r => others.includes(r.item));
  const selected = [item,...included.map(r => r.item)];
  const valid = validFit([current,...included]);
  const fromRoom = () => {
    let off: Record<string,boolean> = {};
    try { off = JSON.parse(localStorage.getItem('sf3d.outfit.' + rigged) || '{}') || {}; } catch { /* default outfit */ }
    setOthers(options.filter(r => !off[r.item] && validFit([current,r])).map(r => r.item));
  };
  return <>
    <Button size="compact-sm" variant="light" onClick={() => show(true)}>{t('web.fit_check')}</Button>
    <Modal opened={opened} onClose={() => show(false)} title={t('web.fit_check') + ' · ' + item} size="lg">
      <Stack gap="sm">
        <Text size="sm">{t('web.fit_check_saved')}</Text>
        <Group gap="xs">
          <Button size="xs" variant="default" disabled={scanning} onClick={() => setOthers([])}>{t('web.fit_solo')}</Button>
          <Button size="xs" variant="default" disabled={scanning} onClick={fromRoom}>{t('web.fit_with_room')}</Button>
        </Group>
        <MultiSelect label={t('web.fit_neighbors')} searchable clearable disabled={scanning}
          data={options.map(r => ({ value:r.item, label:r.item+' · '+r.label, disabled:!validFit([current,r]) }))}
          value={included.map(r => r.item)} onChange={setOthers} />
        {!valid && <Text size="xs" c="yellow.5">{t('web.motion_empty')}</Text>}
        <LayerScan rigged={rigged} selected={selected} focus={item} strength={100} rows={rows}
          reload={reload} task={scan} disabled={pending || exporting} valid={valid} />
      </Stack>
    </Modal>
  </>;
}

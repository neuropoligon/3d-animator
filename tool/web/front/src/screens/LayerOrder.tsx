import { useState } from 'react';
import { Alert, Button, Group, Stack, Text } from '@mantine/core';
import { post } from '../api';
import { ZoomImage } from '../components/Zoom';
import { useI18n } from '../i18n';

export interface OrderTrial {
  item: string; base: string; previous: number; target: number;
  before: number; after: number; flagged: number; improved: boolean;
  view: string; original: string; clip: string; frame: number; yaw: number;
}

//#GPT: Persist a tested override only after a click. Keep the original findings visible for comparison.
export default function LayerOrder({ trial, rigged, token, changed, disabled, flagged, current, reload }: {
  trial: OrderTrial; rigged: string; token?: string; changed: boolean; disabled: boolean; flagged: number;
  current?: number | null; reload: () => void;
}) {
  const { t, lang } = useI18n();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [failed, setFailed] = useState(false);
  const applied = current === trial.target;
  const stale = current !== trial.previous && !applied;
  const images = [trial.original, trial.view];
  const captions = [trial.previous,trial.target].map(layer =>
    t('web.order_caption', trial.item, layer.toLocaleString(lang), trial.clip, trial.frame, trial.yaw));
  const save = async () => {
    setBusy(true);
    try {
      const res = await post<{ok: boolean; log: string}>('/api/equip/action',
        {action: 'layer_order', rigged, report: token, undo: applied});
      setMessage(res.log);
      setFailed(!res.ok);
      reload();
    } catch (e) { setFailed(true); setMessage(String(e)); }
    finally { setBusy(false); }
  };
  return <Alert color={trial.improved ? 'blue' : 'yellow'}
    title={t(trial.improved ? 'web.order_title' : 'web.order_keep')}>
    <Stack gap="xs">
      <Text size="sm">{t('web.order_move',trial.item,trial.base,trial.previous.toLocaleString(lang),trial.target.toLocaleString(lang))}</Text>
      <Text size="sm" fw={600}>{t('web.order_result',trial.before,trial.after,flagged,trial.flagged)}</Text>
      <Group gap="xs" wrap="nowrap">
        {images.map((src,i) => <Stack key={src} gap={3} w="48%">
          <Text size="xs">{captions[i]}</Text>
          <ZoomImage src={src} group={images} captions={captions} caption={captions[i]} w="100%" fit="contain"/>
        </Stack>)}
      </Group>
      {trial.improved && !changed && (token && !stale ?
        <Button size="xs" variant={applied ? 'default' : 'filled'} loading={busy} disabled={disabled}
          onClick={save}>{t(applied ? 'web.order_undo' : 'web.order_apply')}</Button>
        : <Text size="sm">{t('web.order_stale')}</Text>)}
      {message && <Text size="sm" role="status" c={failed ? 'red.5' : undefined}>{message}</Text>}
      <Text size="xs">{t('web.order_original')}</Text>
    </Stack>
  </Alert>;
}

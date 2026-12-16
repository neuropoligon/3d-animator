import { useState } from 'react';
import { Alert, Button, Group, Modal, Stack, Text } from '@mantine/core';
import { post, type TaskSummary } from '../api';
import { useI18n } from '../i18n';
import { ZoomImage } from '../components/Zoom';

import LayerOrder, { type OrderTrial } from './LayerOrder';

interface Hit {
  outer: string; inner: string | null; clip: string; frame: number; yaw: number;
  pixels: number; view: string; crop: string; count: number; outerLayer: number; innerLayer: number | null;
}
interface Report {
  advice?: OrderTrial; report?: string; trialFailed?: boolean;
  openings?: Hit[]; openingViews?: number;
  autoBelts?: Record<string, number>;
  hits: Hit[]; clips: number; views: number; flagged: number; cropped: number;
  selected: string[]; unseen: string[]; strength: number;
}

//#GPT: Show suspected overlaps separately from exposed skin and retain the exact pose with each example.
export default function LayerScan({ rigged, selected, strength, task, disabled, valid, rows, reload }: {
  rows: {item: string; layer: number | null}[]; reload: () => void;
  rigged: string; selected: string[]; strength: number; task?: TaskSummary; disabled: boolean; valid: boolean;
}) {
  const { t, lang } = useI18n();
  const [opened, show] = useState(false);
  const [showOpenings, toggleOpenings] = useState(false);
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState('');
  const pending = posting || task?.status === 'queued' || task?.status === 'running';
  const report: Report | undefined = task?.status === 'done' ? task.result : undefined;
  const changed = report && (report.strength !== strength || selected.length !== report.selected.length ||
    selected.some(item => !report.selected.includes(item)));
  const countOk = selected.length >= 2 && selected.length <= 24;
  const submit = async () => {
    setPosting(true); setError('');
    try {
      await post('/api/equip/action', { action: 'layer_scan', rigged, selected, strap_strength: strength });
    } catch (e) { setError(String(e)); }
    finally { setPosting(false); }
  };
  const gaps = report?.openings ?? [];
  const hits = [...(report?.hits ?? [])].sort((a,b) => Number(!a.inner) - Number(!b.inner));
  const pair = (h: Hit) => t('web.scan_pair', h.inner ?? t('web.scan_skin'), h.outer);
  const closeReport = () => {
    if (!document.querySelector('.zoom-host')) show(false);
  };
  const pose = (h: Hit) => t('web.scan_pose', h.clip, h.frame, h.yaw, h.pixels);
  const captions = hits.map(h => pair(h) + ' · ' + pose(h));
  return <>
    <Button size="xs" variant="default" disabled={disabled || !valid || !countOk} loading={pending}
      onClick={submit}>{t('web.scan_start')}</Button>
    <Text size="xs" c="dimmed">{t(pending ? 'web.scan_wait' : countOk ? 'web.scan_hint' : 'web.scan_count')}</Text>
    {(error || task?.status === 'error') && <Text size="xs" c="rust">{error || task?.error}</Text>}
    {report && !pending && <>
      {changed && <Text size="xs" c="yellow.5">{t('web.scan_changed')}</Text>}
      <Button size="xs" variant="light" onClick={() => show(true)}>
        {t('web.scan_open', report.hits.length)}
      </Button>
      <Modal opened={opened} onClose={closeReport} title={t('web.scan_title')} size="lg">
        <Stack gap="sm">
          {changed && <Alert color="yellow">{t('web.scan_changed')}</Alert>}
          <Text size="sm">{report.selected.join(' · ')}</Text>
          {Object.entries(report.autoBelts ?? {}).map(([item, layer]) =>
            <Text key={item} size="sm" c="teal.4">{t('web.scan_auto_belt', item, layer.toLocaleString(lang))}</Text>
          )}
          <Text fw={600}>{t('web.scan_summary', report.views, report.flagged)}</Text>
          <Text size="sm">{t('web.scan_scope', report.clips, report.cropped)}</Text>
          {!!report.unseen.length && <Text c="yellow.5">{t('web.scan_unseen',report.unseen.join(', '))}</Text>}
          <Text size="sm" c="dimmed">{t('web.scan_limit')}</Text>
          {gaps.length > 0 && <>
            <Button size="xs" variant="default" aria-expanded={showOpenings}
              onClick={() => toggleOpenings(v => !v)}>
              {t(showOpenings ? 'web.scan_hide_gaps' : 'web.scan_show_gaps', report.openingViews)}
            </Button>
            {showOpenings && <Stack gap="xs">
              <Text size="xs" c="dimmed">{t('web.scan_gap_note')}</Text>
              {gaps.map(g => <Group key={g.view} wrap="nowrap">
                <ZoomImage src={g.crop} caption={pair(g) + ' · ' + pose(g)} w={90} fit="contain"/>
                <Stack gap={2}>
                  <Text size="sm">{pair(g)} · {t('web.scan_repeat', g.count)}</Text>
                  <Text size="xs">{pose(g)}</Text>
                </Stack>
              </Group>)}
            </Stack>}
          </>}
          {report.trialFailed && <Text size="sm" c="yellow.5">{t('web.order_failed')}</Text>}
          {report.advice && <LayerOrder key={task?.id} trial={report.advice} token={report.report} rigged={rigged}
            current={rows.find(r => r.item === report.advice?.item)?.layer} reload={reload}
            changed={!!changed} disabled={disabled} flagged={report.flagged}/>}
          {hits.map((h,i) => <Stack key={h.view} gap={4}>
            <Text fw={600}>{pair(h)}</Text>
            <Text size="sm">{pose(h)}</Text>
            <Text size="xs" c="dimmed">{t('web.scan_repeat',h.count)}
              {h.inner && ' · ' + t('web.scan_layers',h.innerLayer,h.outerLayer)}</Text>
            <Group gap="xs" wrap="nowrap">
              <ZoomImage src={h.view} group={hits.map(v => v.view)} captions={captions}
                caption={captions[i]} w="62%" fit="contain" />
              <ZoomImage src={h.crop} caption={captions[i]} w="34%" fit="contain" />
            </Group>
          </Stack>)}
        </Stack>
      </Modal>
    </>}
  </>;
}

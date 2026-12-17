import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Group, Modal, Stack, Text } from '@mantine/core';
import { live, post, useStore, type TaskSummary } from '../api';
import { useI18n } from '../i18n';
import { ZoomImage } from '../components/Zoom';

import JointReview, { type JointReport } from './JointReview';
import LayerOrder, { type OrderTrial } from './LayerOrder';

interface Hit {
  trianglePairs?: number | null;
  outer: string; inner: string | null; clip: string; frame: number; yaw: number;
  pixels: number; view: string; crop: string; count: number; outerLayer: number; innerLayer: number | null;
}
interface Report {
  joints?: JointReport[]; triangleError?: string;
  feedback?: string[]; feedbackBefore?: number;
  armLimit?: string[]; confirmedBefore?: number; crossingViews?: number;
  focus?: string;
  projectStamp?: string;
  layers?: Record<string,number>;
  fit?: { masks: Record<string,number>; adjusted: string[]; bands: number; skipped: string[] };
  advice?: OrderTrial; report?: string; trialFailed?: boolean;
  openings?: Hit[]; openingViews?: number;
  autoBelts?: Record<string, number>;
  hits: Hit[]; clips: number; views: number; flagged: number; cropped: number;
  selected: string[]; unseen: string[]; strength: number;
}

//#GPT: Show suspected overlaps separately from exposed skin and retain the exact pose with each example.
//#GPT: Distinguish verified motion improvements from rejected arm trials.
export default function LayerScan({ rigged, selected, strength, task: latest, disabled, valid, rows, reload, focus, automatic }: {
  automatic?: boolean;
  focus?: string;
  rows: {item: string; layer: number | null}[]; reload: () => void;
  rigged: string; selected: string[]; strength: number; task?: TaskSummary; disabled: boolean; valid: boolean;
}) {
  const { t, lang } = useI18n();
  const [opened, show] = useState(false);
  const [showOpenings, toggleOpenings] = useState(false);
  const [submitted, setSubmitted] = useState('');
  const [owned, setOwned] = useState('');
  const ownTask = useStore(live, s => s.tasks[owned]);
  const task = automatic && owned ? ownTask : latest;
  const [jumping, setJumping] = useState(false);
  const [jumpError, setJumpError] = useState('');
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState('');
  const pending = posting || task?.status === 'queued' || task?.status === 'running';
  //#GPT: Never show a different item's diagnostics as this editor's result.
  const result: Report | undefined = task?.status === 'done' ? task.result : undefined;
  const report = !focus || result?.focus === focus ? result : undefined;
  const changed = report && (report.strength !== strength || selected.length !== report.selected.length ||
    selected.some(item => !report.selected.includes(item)));
  //#GPT: Open only the report requested from this screen, never a historical task on mount.
  useEffect(() => {
    if (submitted && submitted === task?.id && report) {
      setSubmitted(''); toggleOpenings(false); setJumpError(''); show(true);
    }
  }, [submitted, task?.id, report]);
  const jump = async (hit?: Hit) => {
    if (!report?.report || jumping || changed) return;
    setJumping(true); setJumpError('');
    try {
      const result = await post<{ok:boolean;log?:string}>('/api/equip/action', {
        action:'review_hit', rigged, report:report.report, ...(hit ? {hit:report.hits.indexOf(hit)} : {outfit:true})
      });
      if (!result.ok) setJumpError(result.log || t('web.order_stale'));
    } catch (e) { setJumpError(String(e)); }
    finally { setJumping(false); }
  };
  const countOk = selected.length >= 1 && selected.length <= 24;
  const submit = async () => {
    setPosting(true); setError('');
    try {
      const response = await post<{task:TaskSummary}>('/api/equip/action', {
        action: 'layer_scan', rigged, selected, focus, strap_strength: strength
      });
      if (automatic) setOwned(response.task.id);
      setSubmitted(response.task.id);
    } catch (e) { setError(String(e)); }
    finally { setPosting(false); }
  };
  //#GPT: One request per mounted save, even in StrictMode. Wait for any previous fit job.
  const started = useRef(false);
  useEffect(() => {
    if (!automatic || started.current || disabled || pending || !valid || !countOk) return;
    started.current = true;
    void submit();
  });
  const gaps = report?.openings ?? [];
  const rank = (h: Hit) => (focus && ![h.inner,h.outer].includes(focus) ? 2 : 0) + Number(!h.inner);
  const hits = [...(report?.hits ?? [])].sort((a,b) => rank(a) - rank(b));
  const pair = (h: Hit) => t('web.scan_pair', h.inner ?? t('web.scan_skin'), h.outer);
  const closeReport = () => {
    if (!document.querySelector('.zoom-host')) show(false);
  };
  const pose = (h: Hit) => t('web.scan_pose', h.clip, h.frame, h.yaw, h.pixels);
  const captions = hits.map(h => pair(h) + ' · ' + pose(h));
  return <>
    {!automatic && <Button size="sm" fullWidth disabled={disabled || !valid || !countOk} loading={pending}
      onClick={submit}>{t('web.scan_start')}</Button>}
    {(!automatic || pending) && <Text size="xs" c="dimmed">{pending ? (task?.status === 'running' && task.last || t('web.scan_wait')) : t(countOk ? 'web.scan_hint' : 'web.scan_count')}</Text>}
    {(error || task?.status === 'error') && <Text size="xs" c="rust">{error || task?.error}</Text>}
    {report && !pending && (!automatic || owned === task?.id) && <>
      {changed && <Text size="xs" c="yellow.5">{t('web.scan_changed')}</Text>}
      <Button size="xs" variant="light" onClick={() => show(true)}>
        {t('web.scan_open', report.hits.length)}
      </Button>
      <Modal opened={opened} onClose={closeReport} title={t('web.scan_title')} size="lg">
        <Stack gap="sm">
          {changed && <Alert color="yellow">{t('web.scan_changed')}</Alert>}
          <Button variant="light" disabled={disabled || !valid || !countOk} onClick={() => { show(false); void submit(); }}>
            {t('web.fit_repeat')}
          </Button>
          {report.projectStamp && <Button disabled={changed || disabled || jumping} onClick={() => jump()}>
            {t('web.auto_room')}
          </Button>}
          {!!report.armLimit?.length && <Alert color="yellow">{t('web.arm_limit',report.armLimit.join(', '))}</Alert>}
          {!!report.feedback?.length && <Text size="sm" c="teal.4">
            {t('web.feedback_used', report.feedback.join(', '))}
            {report.confirmedBefore != null && report.crossingViews != null
              ? ' · ' + t('web.arm_verified', report.confirmedBefore, report.crossingViews)
              : report.feedbackBefore != null && ' · ' + t('web.feedback_count', report.feedbackBefore, report.flagged)}
          </Text>}
          {report.fit && report.layers ? <details>
            <summary>{t('web.auto_summary', report.selected.length, report.fit.bands)}</summary>
            {Object.entries(report.layers).sort((a,b) => a[1]-b[1]).map(([item,layer]) =>
              <Text key={item} size="sm">{t('web.auto_layer',layer.toLocaleString(lang),item)}
                {report.fit?.adjusted.includes(item) && ' · '+t('web.auto_mesh')}
                {report.fit?.masks[item] != null && ' · '+t('web.auto_mask',report.fit.masks[item])}
              </Text>)}
            {!!report.fit.skipped.length && <Text c="yellow.5" size="sm">{t('web.auto_skip',report.fit.skipped.join(', '))}</Text>}
          </details> : <Text size="sm">{report.selected.join(' · ')}</Text>}
          {Object.entries(report.autoBelts ?? {}).map(([item, layer]) =>
            <Text key={item} size="sm" c="teal.4">{t('web.scan_auto_belt', item, layer.toLocaleString(lang))}</Text>
          )}
          <Text fw={600}>{t('web.scan_summary', report.views, report.flagged)}</Text>
          <Text size="sm">{t('web.scan_scope', report.clips, report.cropped)}</Text>
          {!!report.unseen.length && <Text c="yellow.5">{t('web.scan_unseen',report.unseen.join(', '))}</Text>}
          <Text size="sm" c="dimmed">{t('web.scan_limit')}</Text>
          {report.triangleError && <Text size="sm" c="yellow.5">{t('web.joint_unchecked')}</Text>}
          {!!report.joints?.length && <JointReview rows={report.joints}/>}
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
          {report.projectStamp && hits.length > 0 && <Text size="xs" c="dimmed">{t('web.auto_pause')}</Text>}
          {jumpError && <Alert color="red" role="alert">{jumpError}</Alert>}
          {hits.map((h,i) => <Stack key={h.view} gap={4}>
            <Text fw={600}>{pair(h)}</Text>
            {h.trianglePairs != null && <Text size="xs" c={h.trianglePairs ? 'orange.4' : 'dimmed'}>
              {t(h.trianglePairs ? 'web.joint_sample' : 'web.joint_unknown')}
            </Text>}
            <Group justify="space-between">
              <Text size="sm">{pose(h)}</Text>
              {report.projectStamp && <Button size="compact-xs" variant="light" disabled={changed || disabled || jumping}
                onClick={() => jump(h)}>{t('web.auto_jump')}</Button>}
            </Group>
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

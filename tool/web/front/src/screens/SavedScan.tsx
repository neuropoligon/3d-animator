import { useEffect, useState } from 'react';
import { Alert } from '@mantine/core';
import { useT } from '../i18n';
import type { MadeRow } from './EquipSteps';
import LayerScan from './LayerScan';
import { useFitJobs, validFit } from './fitJobs';

//#GPT: Only the current editor may request a scan. Keep the saved layer set independent of later edits.
export default function SavedScan({ rigged, rows, reload }: {
  rigged: string; rows: MadeRow[]; reload: () => void;
}) {
  const t = useT();
  const [job, set] = useState<{selected:string[]; id:number}>();
  const { scan, pending, exporting } = useFitJobs(rigged);
  useEffect(() => {
    const receive = (e: MessageEvent) => {
      if (e.origin !== location.origin || e.data?.type !== 'sf3d-fit-saved' || e.data.rigged !== rigged) return;
      if (!Array.from(document.querySelectorAll<HTMLIFrameElement>('.equip iframe')).some(f => f.contentWindow === e.source)) return;
      const { item, under } = e.data;
      if (!item || typeof item !== 'string' || !Array.isArray(under) || !under.every(i => typeof i === 'string')) return;
      set({ selected: Array.from(new Set<string>([item,...under])), id: Date.now() });
      reload();
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, [rigged, reload]);
  if (!job) return null;
  const included = rows.filter(r => job.selected.includes(r.item) && r.layer != null);
  const ok = included.length === job.selected.length && included.length <= 24 && validFit(included);
  return <div style={{position:'absolute',right:14,bottom:12,zIndex:15,maxWidth:360}}>
    {ok ? <LayerScan key={job.id} automatic rigged={rigged} selected={job.selected} focus={job.selected[0]}
      strength={100} rows={rows} reload={reload} task={scan} disabled={pending || exporting} valid={ok} />
      : <Alert color="yellow" withCloseButton onClose={() => set(undefined)}>{t('web.motion_empty')}</Alert>}
  </div>;
}

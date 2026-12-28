import { live, useStore, type TaskSummary } from '../api';
import type { MadeRow } from './EquipSteps';

//#GPT: Editors and the fitting room must agree on which outfits can use the motion pipeline.
export function validFit(rows: MadeRow[]) {
  const shells = rows.filter(r => !r.openShoe && ['cuirass','footwear'].includes(r.piece || ''));
  return rows.some(r => r.layer != null) && new Set(shells.map(r => r.piece)).size === shells.length;
}

export const latest = (tasks: Record<string, TaskSummary>, rigged: string, item: string, action: string) =>
  Object.values(tasks).filter((x) => x.kind === 'equip' && x.meta?.rigged === rigged && x.meta?.action === action && (!item || x.meta?.item === item))
    .sort((a, b) => Number(b.id) - Number(a.id))[0];

export function useFitJobs(rigged: string) {
  const tasks = useStore(live, s => s.tasks);
  const motion = latest(tasks, rigged, '', 'motion_fit');
  const scan = latest(tasks, rigged, '', 'layer_scan');
  const pack = latest(tasks, rigged, '', 'outfit_export');
  const skin = latest(tasks, rigged, '', 'skin_fix');
  const busy = (task?: TaskSummary) => task?.status === 'queued' || task?.status === 'running';
  return { motion, scan, pack, skin, mending: busy(skin), exporting: busy(pack), scanning: busy(scan), pending: busy(motion) };
}

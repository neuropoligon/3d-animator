import { useEffect, useState } from 'react';
import { Button, Select, Text } from '@mantine/core';
import { useT } from '../i18n';
import type { MadeRow } from './EquipSteps';
import ItemScan from './ItemScan';
import ZoneEditor from './ZoneEditor';

//#GPT: The active item comes from the actual GLB editor, including its own saved-item tiles.
export default function FitBar({ rows, rigged, select, generate, room, reload, scanRows }: {
  scanRows: MadeRow[]; reload: () => void;
  rows: MadeRow[]; rigged: string; select: (item: string) => void;
  generate: (item: string) => void; room: () => void;
}) {
  const t = useT();
  const [active, setActive] = useState('');
  const [paint, setPaint] = useState(false);
  useEffect(() => {
    const receive = (e: MessageEvent) => {
      if (e.origin !== location.origin || e.data?.type !== 'sf3d-wear-active') return;
      const frame = document.querySelector<HTMLIFrameElement>('.equip .eq-cover iframe');
      if (!frame || e.source !== frame.contentWindow) return;
      setActive(e.data.item || '');
      setPaint(false);
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, []);
  //#GPT: Use the same selection handler as the saved-item tiles. Rebuild only for a newly added item.
  const choose = (item: string) => {
    const frame = document.querySelector<HTMLIFrameElement>('.equip .eq-cover iframe');
    const doc = frame?.contentDocument;
    const saved = doc?.querySelector<HTMLSelectElement>('#wSaved');
    const button = doc?.querySelector<HTMLButtonElement>('#wOpen');
    const option = saved && Array.from(saved.options).find(o => o.textContent === item);
    setActive('');
    if (saved && option && button && !button.disabled) {
      saved.value = option.value;
      button.click();
    } else select(item);
  };
  const available = rows.filter(r => r.canFit);
  const current = available.find(r => r.item === active);
  return <>
    <Select size="xs" searchable placeholder={t('web.fit_pick')} aria-label={t('web.fit_pick')}
      style={{ flex: '1 1 260px', maxWidth: 380 }} value={current?.item ?? null} allowDeselect={false}
      data={available.map(r => ({ value:r.item, label:r.item+' · '+t(r.editable?'web.fit_generated':'web.fit_imported') }))}
      onChange={value => { if (value) choose(value); }} />
    {current && <ItemScan key={current.item} item={current.item} rigged={rigged} rows={scanRows} reload={reload} />}
    {current?.editable && <Button size="compact-sm" variant="light" onClick={() => generate(current.item)}>{t('web.fit_parameters')}</Button>}
    {current && ['cuirass','pauldron','footwear'].includes(current.piece || '') &&
      <Button size="compact-sm" variant="light" onClick={() => setPaint(true)}>{t('web.zones')}</Button>}
    {paint && current && <ZoneEditor rigged={rigged} row={current} close={() => setPaint(false)} />}
    <Text size="xs" c="dimmed" truncate style={{flex:1}}>{t(current?.editable?'web.fit_keep':'web.about_eq_ready')}</Text>
    <Button size="compact-sm" variant="subtle" onClick={room}>{t('web.fit_outfit')}</Button>
  </>;
}

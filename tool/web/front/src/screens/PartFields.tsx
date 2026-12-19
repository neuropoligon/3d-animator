import { Checkbox, ColorInput, Group, SegmentedControl, Slider, Text, TextInput } from '@mantine/core';
import { useT } from '../i18n';

export const PARTS0 = { seed: 1, iris: '#4d8033', tongue: '#b8545c', eye_style: 'real', iris_size: 0, pupil: 0.42, slit: false, sclera: 0, veins: 0.35,
  per_side: 7, missing: '', missing_rand: 0, yellow: 0.15, crooked: 0.2, t_height: 1, t_volume: 1, canines: true, fangs: 0, upperTusks: 0, lowerTusks: 0 };
export type Parts = typeof PARTS0;

export function Sl({ label, value, min, max, step, onChange, info }: { label: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void; info?: string }) {
  return (
    <div>
      <Group justify="space-between" gap={4}><Text size="xs">{label}</Text><Text size="xs" c="dimmed">{value}</Text></Group>
      <Slider thumbLabel={label} size="sm" min={min} max={max} step={step} value={value} onChange={onChange} label={null} />
      {info && <div className="field-note">{info}</div>}
    </div>
  );
}

//#GPT: share eye and tooth settings between the standalone kit and the character builder.
export function PartFields({ q, set, section }: {
  q: Parts; set: (patch: Partial<Parts>) => void; section?: 'eyes' | 'teeth';
}) {
  const t = useT();
  return <>
    {section !== 'teeth' && <>
          <Text size="sm" fw={600} mt="xs">{t('web.face_eyes')}</Text>
          <Group grow>
            <ColorInput size="xs" label={t('face.iris')} swatches={['#149ada','#4d8033','#905c22','#e5ac25','#a62f23','#8773cb','#728894']} value={q.iris} onChange={(v) => set({ iris: v })} />
            {!section && <ColorInput size="xs" label={t('face.tongue')} value={q.tongue} onChange={(v) => set({ tongue: v })} />}
          </Group>
          <div>
            <Text size="xs" mb={4}>{t('face.eye_style')}</Text>
            <SegmentedControl fullWidth size="xs" value={q.eye_style} onChange={(v) => set({ eye_style: v })}
              data={[{ value: 'real', label: t('face.realistic') }, { value: 'anime', label: t('face.anime') }]} />
          </div>
          <Sl label={t('face.iris_size_0_by_the_style_32_50')} value={q.iris_size} min={0} max={70} step={1} onChange={(v) => set({ iris_size: v })} />
          <Sl label={t('face.pupil_share_of_the_iris')} value={q.pupil} min={0.25} max={0.7} step={0.01} onChange={(v) => set({ pupil: v })} />
          <Checkbox size="xs" label={t('face.vertical_pupil_creatures')} checked={q.slit} onChange={(e) => set({ slit: e.currentTarget.checked })} />
          <Sl label={t('face.yellowness_of_the_white')} value={q.sclera} min={0} max={1} step={0.05} onChange={(v) => set({ sclera: v })} />
          <Sl label={t('face.veins_on_the_white')} value={q.veins} min={0} max={1} step={0.05} onChange={(v) => set({ veins: v })} />
    </>}
    {section !== 'eyes' && <>
          <Text size="sm" fw={600} mt="xs">{t('web.face_teeth')}</Text>
          <Checkbox size="xs" label={t('face.fangs_off_fangs_like_incisors')} checked={q.canines} onChange={(e) => set({ canines: e.currentTarget.checked })} />
          {q.canines && <>
            <Sl label={t('web.tusk_lower')} value={q.lowerTusks} min={0} max={1} step={0.05} onChange={v => set({lowerTusks:v})} />
            <Sl label={t('web.tusk_upper')} value={q.upperTusks} min={0} max={1} step={0.05} onChange={v => set({upperTusks:v})} />
            <Sl label={t('face.fang_length')} value={q.fangs} min={0} max={1} step={0.05} onChange={(v) => set({ fangs: v })} />
          </>}
          <Sl label={t('face.teeth_per_half_arch')} value={q.per_side} min={4} max={8} step={1} onChange={(v) => set({ per_side: v })} />
          <TextInput size="xs" label={t('face.missing_teeth_e_g_u2_l4')} value={q.missing} onChange={(e) => set({ missing: e.currentTarget.value })} />
          <Sl label={t('face.random_gaps_share')} value={q.missing_rand} min={0} max={0.6} step={0.05} onChange={(v) => set({ missing_rand: v })} />
          <Sl label={t('face.teeth_yellowness_1_rotten_brown')} value={q.yellow} min={0} max={1} step={0.05} onChange={(v) => set({ yellow: v })} />
          <Sl label={t('face.teeth_crookedness')} value={q.crooked} min={0} max={1} step={0.05} onChange={(v) => set({ crooked: v })} />
          <Sl label={t('face.teeth_height')} value={q.t_height} min={0.5} max={1.6} step={0.05} onChange={(v) => set({ t_height: v })} />
          <Sl label={t('face.teeth_volume')} value={q.t_volume} min={0} max={1} step={0.05} onChange={(v) => set({ t_volume: v })} info={t('face.0_a_solid_white_strip_1_separate')} />
    </>}
  </>;
}

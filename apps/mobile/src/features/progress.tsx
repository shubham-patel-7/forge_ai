import { View } from 'react-native';
import Svg, { Line, Polyline, Rect } from 'react-native-svg';

import type { PersonalRecord } from '@/api/forge';
import { AppText } from '@/components/AppText';
import { Pill } from '@/components/Card';
import { formatMass, type UnitSystem } from '@/lib/units';
import { useTheme } from '@/theme';

const KIND: Record<PersonalRecord['record_type'], string> = {
  e1rm: 'Estimated 1RM',
  load: 'Heaviest set',
  reps_at_load: 'Most reps',
  time_at_distance: 'Fastest',
  jump_height: 'Highest jump',
};

export function describeRecord(r: PersonalRecord, system: UnitSystem): string {
  const { value, unit } = r.value;
  const amount =
    unit === 'kg' ? formatMass(value, system) : unit === 's' ? `${value.toFixed(2)} s` : `${value} ${unit}`;
  const kind = r.record_type === 'time_at_distance' ? `${KIND.time_at_distance} ${r.distance_m} m` : KIND[r.record_type];
  return `${kind}: ${amount}`;
}

/** One record line; an e1RM is always marked as an estimate (rule 8). */
export function RecordRow({ record, system, showName }: { record: PersonalRecord; system: UnitSystem; showName?: boolean }) {
  const { space } = useTheme();
  return (
    <View style={{ gap: space.xs }}>
      {showName ? <AppText variant="bodyStrong">{record.exercise_name}</AppText> : null}
      <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <AppText>{describeRecord(record, system)}</AppText>
        {record.value.source === 'estimated' ? <Pill label="Estimate" tone="estimate" /> : null}
      </View>
      <AppText variant="caption" tone="faint">
        {record.achieved_on}
      </AppText>
    </View>
  );
}

const HEIGHT = 120;
const WIDTH = 300;

/** Vertical bars with an optional dashed reference line (a safety cap or a weekly plan). */
export function Bars({ values, reference, label }: { values: number[]; reference?: number | null; label: string }) {
  const { colors } = useTheme();
  const top = Math.max(1, reference ?? 0, ...values) * 1.1;
  const step = WIDTH / Math.max(values.length, 1);
  const y = (v: number) => HEIGHT - (v / top) * HEIGHT;
  return (
    <Svg width="100%" height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} accessibilityLabel={label}>
      {values.map((v, i) => (
        <Rect key={i} x={i * step + step * 0.15} y={y(v)} width={step * 0.7} height={HEIGHT - y(v)} rx={3} fill={colors.accent} />
      ))}
      {reference ? (
        <Line x1={0} x2={WIDTH} y1={y(reference)} y2={y(reference)} stroke={colors.warning} strokeDasharray="6 4" strokeWidth={1.5} />
      ) : null}
    </Svg>
  );
}

/** A line through the points, scaled to their own range. */
export function Trend({ values, label }: { values: number[]; label: string }) {
  const { colors } = useTheme();
  if (values.length === 0) return null;
  const low = Math.min(...values);
  const span = Math.max(...values) - low || 1;
  const x = (i: number) => (values.length === 1 ? WIDTH / 2 : (i / (values.length - 1)) * (WIDTH - 12) + 6);
  const y = (v: number) => HEIGHT - 8 - ((v - low) / span) * (HEIGHT - 16);
  return (
    <Svg width="100%" height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} accessibilityLabel={label}>
      <Polyline
        points={values.map((v, i) => `${x(i)},${y(v)}`).join(' ')}
        fill="none"
        stroke={colors.estimate}
        strokeWidth={2.5}
      />
      {values.map((v, i) => (
        <Rect key={i} x={x(i) - 3} y={y(v) - 3} width={6} height={6} rx={3} fill={colors.estimate} />
      ))}
    </Svg>
  );
}

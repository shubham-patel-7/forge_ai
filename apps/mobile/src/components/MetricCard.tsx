import { View } from 'react-native';

import type { LabelledValue } from '@/api/forge';
import { useTheme } from '@/theme';

import { AppText } from './AppText';
import { Card, Pill } from './Card';

const SOURCE_LABEL: Record<LabelledValue['source'], string> = {
  estimated: 'Estimate',
  calculated: 'Calculated',
  measured: 'Measured',
  user_entered: 'You entered',
};

interface Props {
  title: string;
  value: LabelledValue;
  /** The number as it should be read, already converted and rounded for display. */
  display: string;
  unit: string;
  detail?: string;
}

/**
 * One number with where it came from. Estimates and calculations take the `estimate`
 * colour and a visible tag, so they can never be mistaken for a measurement (rule 8).
 */
export function MetricCard({ title, value, display, unit, detail }: Props) {
  const { space } = useTheme();
  const derived = value.source === 'estimated' || value.source === 'calculated';
  const label = SOURCE_LABEL[value.source];
  return (
    <Card>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <AppText variant="label" tone="faint">
          {title}
        </AppText>
        <Pill label={label} tone={derived ? 'estimate' : 'success'} />
      </View>
      <View
        accessible
        accessibilityLabel={`${title}: ${display} ${unit}. ${label}.`}
        style={{ flexDirection: 'row', alignItems: 'baseline', gap: space.sm }}
      >
        <AppText variant="numeral" tone={derived ? 'estimate' : 'default'}>
          {display}
        </AppText>
        <AppText tone="muted">{unit}</AppText>
      </View>
      {detail ? <AppText variant="bodyStrong">{detail}</AppText> : null}
      {value.caveat ? (
        <AppText variant="caption" tone="muted">
          {value.caveat}
        </AppText>
      ) : null}
    </Card>
  );
}

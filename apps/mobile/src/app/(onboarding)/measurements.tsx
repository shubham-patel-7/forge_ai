import { router } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { forge, type MeasurementMetric } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Notice, NumberField } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { inToCm, parseNumber, round } from '@/lib/units';
import { TOTAL_STEPS, useDraft } from '@/onboarding/draft';
import { useTheme } from '@/theme';

const GIRTHS: { metric: MeasurementMetric; label: string; hint: string }[] = [
  { metric: 'waist_cm', label: 'Waist', hint: 'At the navel, relaxed, after breathing out' },
  { metric: 'neck_cm', label: 'Neck', hint: 'Just below the Adam’s apple' },
  { metric: 'hip_cm', label: 'Hips', hint: 'At the widest point' },
];

export default function Measurements() {
  const { space } = useTheme();
  const { draft } = useDraft();
  const imperial = draft.unitSystem === 'imperial';
  const [values, setValues] = useState<Record<MeasurementMetric, string>>({
    waist_cm: '',
    neck_cm: '',
    hip_cm: '',
    body_fat_pct: '',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const typed = (Object.keys(values) as MeasurementMetric[]).filter((metric) => values[metric].trim() !== '');
  const invalid = typed.filter((metric) => parseNumber(values[metric]) === null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      for (const metric of typed) {
        const number = parseNumber(values[metric]);
        if (number === null) continue;
        const metricValue = metric === 'body_fat_pct' || !imperial ? number : inToCm(number);
        await forge.saveMeasurement(metric, round(metricValue, 2));
      }
      router.push('/summary');
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepScreen
      step={{ current: 7, total: TOTAL_STEPS }}
      title="Tape measurements"
      intro="Optional. With a waist and neck measurement FORGE can show your waist-to-height ratio and estimate body fat. Skip this if you do not have a tape to hand."
      primary={{
        label: typed.length > 0 ? 'Save and continue' : 'Continue',
        onPress: () => void save(),
        busy,
        disabled: invalid.length > 0,
      }}
      secondary={{ label: 'Skip for now', onPress: () => router.push('/summary') }}
      onBack={() => router.back()}
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {GIRTHS.map((girth) => (
        <NumberField
          key={girth.metric}
          label={girth.label}
          optional
          unit={imperial ? 'in' : 'cm'}
          hint={girth.hint}
          value={values[girth.metric]}
          onChangeText={(text) => setValues((prev) => ({ ...prev, [girth.metric]: text }))}
          error={invalid.includes(girth.metric) ? 'Enter a number.' : null}
        />
      ))}
      <View style={{ gap: space.sm }}>
        <NumberField
          label="Body fat, if you know it"
          optional
          unit="%"
          hint="From a scan, callipers or a figure you trust. Leave empty to use the tape estimate."
          value={values.body_fat_pct}
          onChangeText={(text) => setValues((prev) => ({ ...prev, body_fat_pct: text }))}
          error={invalid.includes('body_fat_pct') ? 'Enter a number.' : null}
        />
        <AppText variant="caption" tone="faint">
          A number you enter here is labelled “You entered”. A tape estimate is always labelled
          “Estimate”.
        </AppText>
      </View>
    </StepScreen>
  );
}

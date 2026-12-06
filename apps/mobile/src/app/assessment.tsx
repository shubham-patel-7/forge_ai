import { router } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type Assessment } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card } from '@/components/Card';
import { Notice, NumberField } from '@/components/Form';
import { MetricCard } from '@/components/MetricCard';
import { Screen } from '@/components/Screen';
import { kgToLb, lbToKg, parseNumber, round } from '@/lib/units';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

// Neutral wording: a range, never a judgement about the person (science spec §2.4).
const CATEGORY: Record<string, string> = {
  underweight: 'Below the healthy range',
  healthy: 'In the healthy range',
  overweight: 'Above the healthy range',
  obese: 'Well above the healthy range',
};
const CUTOFFS = { who: 'WHO', asian: 'WHO Asian', india: 'India consensus' };
const INPUT_LABEL: Record<string, string> = {
  weight_kg: 'Your weight',
  height_cm: 'Your height',
  date_of_birth: 'Your date of birth',
  sex_for_equations: 'An energy equation',
  activity_level: 'Your daily activity',
  waist_cm: 'A waist measurement',
  neck_cm: 'A neck measurement',
  hip_cm: 'A hip measurement',
  body_fat_pct: 'Body fat',
};

function Missing({ entries }: { entries: string[] }) {
  const { space } = useTheme();
  if (entries.length === 0) return null;
  return (
    <Card>
      <AppText variant="label" tone="faint">
        Not shown yet
      </AppText>
      <AppText tone="muted">FORGE does not guess. These are missing:</AppText>
      <View style={{ gap: space.sm }}>
        {entries.map((entry) => {
          const [name = '', reason = ''] = entry.split(/:\s*/, 2);
          return (
            <View key={entry}>
              <AppText variant="bodyStrong">{INPUT_LABEL[name] ?? name}</AppText>
              <AppText variant="caption" tone="muted">
                {reason.charAt(0).toUpperCase() + reason.slice(1)}
              </AppText>
            </View>
          );
        })}
      </View>
    </Card>
  );
}

export default function AssessmentScreen() {
  const { colors, space } = useTheme();
  const { preferences } = useSession();
  const imperial = preferences?.unit_system === 'imperial';
  const { data, error, loading, refreshing, reload } = useLoad<Assessment>(forge.assessment);
  const [weight, setWeight] = useState('');
  const [saving, setSaving] = useState(false);
  const [weightError, setWeightError] = useState<string | null>(null);

  const mass = (kg: number) => (imperial ? round(kgToLb(kg)).toFixed(1) : round(kg).toFixed(1));
  const massUnit = imperial ? 'lb' : 'kg';
  const hidden = data?.safety_notices.some((notice) => notice.code === 'body_metrics_hidden') ?? false;

  async function saveWeight() {
    const typed = parseNumber(weight);
    const kg = typed === null ? null : imperial ? lbToKg(typed) : typed;
    if (kg === null || kg <= 25 || kg >= 400) {
      setWeightError(imperial ? 'Enter a weight between 56 and 880 lb.' : 'Enter a weight between 25 and 400 kg.');
      return;
    }
    setSaving(true);
    setWeightError(null);
    try {
      await forge.logWeight(round(kg, 2));
      setWeight('');
      await reload();
    } catch (caught) {
      setWeightError(describeError(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen
      eyebrow="Assessment"
      title="Your numbers"
      onBack={() => router.back()}
      refreshing={refreshing}
      onRefresh={() => void reload()}
    >
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? (
        <Notice tone="danger" title="Could not load your assessment">
          {error}
        </Notice>
      ) : null}
      {data ? (
        <>
          {data.safety_notices.map((notice) => (
            <Notice key={notice.code} tone="warning">
              {notice.message}
            </Notice>
          ))}

          {data.tdee_kcal ? (
            <MetricCard
              title="Daily energy use"
              value={data.tdee_kcal}
              display={Math.round(data.tdee_kcal.value).toLocaleString()}
              unit="kcal a day"
            />
          ) : null}
          {data.bmr_kcal ? (
            <MetricCard
              title="At rest (BMR)"
              value={data.bmr_kcal}
              display={Math.round(data.bmr_kcal.value).toLocaleString()}
              unit="kcal a day"
              detail={data.bmr_kcal.formula_name === 'katch_mcardle' ? 'Katch-McArdle equation' : 'Mifflin-St Jeor equation'}
            />
          ) : null}
          {data.bmi ? (
            <MetricCard
              title="BMI"
              value={data.bmi}
              display={data.bmi.value.toFixed(1)}
              unit="kg/m²"
              detail={
                data.bmi_category
                  ? `${CATEGORY[data.bmi_category] ?? data.bmi_category} (${CUTOFFS[preferences?.bmi_cutoff_set ?? 'who']} ranges)`
                  : undefined
              }
            />
          ) : null}
          {data.whtr ? (
            <MetricCard
              title="Waist to height"
              value={data.whtr}
              display={data.whtr.value.toFixed(2)}
              unit="ratio"
              detail={
                data.whtr_band === 'below_threshold'
                  ? 'Below 0.5, the usual target'
                  : '0.5 or above. A waist under half your height is the usual target.'
              }
            />
          ) : null}
          {data.body_fat_pct ? (
            <MetricCard
              title="Body fat"
              value={data.body_fat_pct}
              display={data.body_fat_pct.value.toFixed(1)}
              unit="%"
              detail={
                data.lean_mass_kg && data.fat_mass_kg
                  ? `Lean ${mass(data.lean_mass_kg.value)} ${massUnit} · Fat ${mass(data.fat_mass_kg.value)} ${massUnit}`
                  : undefined
              }
            />
          ) : null}

          <Missing entries={data.missing_inputs} />

          {!hidden ? (
            <Card>
              <AppText variant="label" tone="faint">
                Log today’s weight
              </AppText>
              <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'flex-start' }}>
                <NumberField
                  label="Weight"
                  unit={massUnit}
                  value={weight}
                  onChangeText={setWeight}
                  error={weightError}
                />
              </View>
              <Button
                label={saving ? 'Saving…' : 'Save weigh-in'}
                variant="secondary"
                disabled={saving || weight.trim() === ''}
                onPress={() => void saveWeight()}
              />
              <AppText variant="caption" tone="faint">
                One weigh-in a day. Weight moves by a kilo or two from day to day, so trends, which
                arrive with nutrition tracking, matter more than any single reading.
              </AppText>
            </Card>
          ) : null}

          <AppText variant="caption" tone="faint" style={{ textAlign: 'center' }}>
            {data.disclaimer}
          </AppText>
        </>
      ) : null}
    </Screen>
  );
}

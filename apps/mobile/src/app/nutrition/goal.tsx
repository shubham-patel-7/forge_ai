import type { Schemas } from '@forge/api-client';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';

import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { ChoiceList, Chips, Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { macroLine } from '@/nutrition/model';

type GoalType = Schemas['GoalRequest']['goal_type'];

const GOALS: { value: GoalType; label: string; detail: string }[] = [
  { value: 'fat_loss', label: 'Lose fat', detail: 'A modest deficit, protein kept high' },
  { value: 'maintenance', label: 'Maintain', detail: 'Eat at your estimated maintenance' },
  { value: 'muscle_gain', label: 'Build muscle', detail: 'A small surplus sized to your experience' },
  { value: 'recomposition', label: 'Recomposition', detail: 'Maintenance calories, high protein' },
  { value: 'athletic_performance', label: 'Performance', detail: 'Fuel training; carbs follow your day types' },
];

const RATES = [0.25, 0.5, 0.75, 1.0];

export default function GoalScreen() {
  const { profile } = useSession();
  const [goal, setGoal] = useState<GoalType>(
    (GOALS.find((g) => g.value === profile?.primary_goal)?.value ?? 'maintenance') as GoalType,
  );
  const [rate, setRate] = useState<number | null>(0.5);
  const [dayTypes, setDayTypes] = useState<'on' | 'off'>('on');
  const [preview, setPreview] = useState<Schemas['CalculateResponse'] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const body = {
    goal_type: goal,
    ...(goal === 'fat_loss' ? { deficit_input_kind: 'rate_pct' as const, deficit_input_value: rate ?? 0.5 } : {}),
  };

  useEffect(() => {
    let live = true;
    forge.calculate(body).then(
      (r) => live && setPreview(r),
      (e) => live && setError(describeError(e)),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [goal, rate]);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await forge.setGoal({ ...body, day_type_targets: dayTypes === 'on' });
      router.back();
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen eyebrow="Nutrition" title="Goal and targets" onBack={() => router.back()}>
      <ChoiceList choices={GOALS} value={goal} onChange={setGoal} />
      {goal === 'fat_loss' ? (
        <Chips
          label="Rate of loss, % of body weight per week"
          options={RATES.map((r) => ({ value: r, label: `${r}%` }))}
          value={rate}
          onChange={setRate}
        />
      ) : null}
      <Chips
        label="Carbs follow training (heavy, easy and rest days)"
        options={[
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Same every day' },
        ]}
        value={dayTypes}
        onChange={(v) => v && setDayTypes(v)}
      />

      {error ? <Notice tone="danger">{error}</Notice> : null}
      {preview?.status === 'withheld' ? (
        <Notice tone="warning" title="Targets are not set automatically">
          {preview.withheld_reason ?? ''}
        </Notice>
      ) : null}
      {preview?.targets ? (
        <Card>
          <AppText variant="label" tone="faint">
            Daily targets
          </AppText>
          <AppText variant="bodyStrong">{macroLine(preview.targets)}</AppText>
          {preview.maintenance_kcal ? (
            <Row label="Estimated maintenance" value={`${Math.round(preview.maintenance_kcal.value)} kcal`} />
          ) : null}
          {preview.effective_rate_pct_per_week != null && goal === 'fat_loss' ? (
            <Row label="Expected loss" value={`${preview.effective_rate_pct_per_week.toFixed(2)}% a week`} />
          ) : null}
          <Pill label="Estimate" tone="estimate" />
          {preview.rail_notices.map((n) => (
            <Notice key={n.rail} tone="warning" title="Adjusted for safety">
              {n.message}
            </Notice>
          ))}
          <AppText variant="caption" tone="faint">
            {preview.disclaimer}
          </AppText>
        </Card>
      ) : null}

      <Button
        label={saving ? 'Saving…' : 'Use these targets'}
        onPress={() => void save()}
        disabled={saving || !preview?.targets}
      />
    </Screen>
  );
}

import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type Maintenance } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { Chips, Notice, NumberField } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { Trend } from '@/features/progress';
import { words } from '@/features/training';
import { MacroBars } from '@/nutrition/ui';
import { formatMass, lbToKg, parseNumber } from '@/lib/units';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

async function loadNutrition() {
  const [goal, day, weights, habits] = await Promise.all([
    forge.goal(),
    forge.foodDay(),
    forge.weights(60),
    forge.habits(),
  ]);
  const [maintenance, today] = goal ? await Promise.all([forge.maintenance(), forge.macros()]) : [null, null];
  return { goal, day, weights: weights.items, habits, maintenance, today };
}

export default function NutritionScreen() {
  const { colors } = useTheme();
  const { data, error, loading, refreshing, reload } = useLoad(loadNutrition);
  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );

  return (
    <Screen eyebrow="Fuel" title="Nutrition" refreshing={refreshing} onRefresh={() => void reload()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}

      {data && !data.goal ? (
        <Card>
          <AppText variant="heading">Set your targets</AppText>
          <AppText tone="muted">
            Choose a goal and FORGE calculates calories and macros from your profile. Every number is labelled as an
            estimate, and safety floors always apply.
          </AppText>
          <Button label="Set a goal" onPress={() => router.push('/nutrition/goal')} />
        </Card>
      ) : null}

      {data?.goal && data.today ? (
        <Card>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <AppText variant="label" tone="faint">
              Today
            </AppText>
            {data.today.day_type ? <Pill label={`${words(data.today.day_type)} day`} tone="accent" /> : null}
          </View>
          <MacroBars eaten={data.day.totals} target={data.today.targets} />
          <AppText variant="caption" tone="faint">
            Targets are calculated ({data.today.formula_name} v{data.today.formula_version}), not measured.
          </AppText>
          <Button label="Food log" onPress={() => router.push('/nutrition/log')} />
        </Card>
      ) : null}

      {data?.goal ? (
        <Card>
          <AppText variant="label" tone="faint">
            Plan and tools
          </AppText>
          <NavRow icon="calendar-outline" label="Meal plan" detail="A week of meals for your targets" onPress={() => router.push('/nutrition/plan')} />
          <NavRow icon="flag-outline" label="Goal and targets" detail={words(data.goal.goal_type)} onPress={() => router.push('/nutrition/goal')} />
          <NavRow icon="restaurant-outline" label="Recipes and custom foods" detail="Build your own" onPress={() => router.push('/nutrition/recipe')} />
        </Card>
      ) : null}

      {data ? <WeightCard weights={data.weights} onSaved={reload} /> : null}
      {data?.maintenance ? <MaintenanceCard estimate={data.maintenance} onChanged={reload} /> : null}
      {data && data.habits.length > 0 ? <HabitsCard habits={data.habits} onSaved={reload} /> : null}
    </Screen>
  );
}

function WeightCard({ weights, onSaved }: { weights: Awaited<ReturnType<typeof loadNutrition>>['weights']; onSaved: () => Promise<void> }) {
  const { preferences } = useSession();
  const system = preferences?.unit_system ?? 'metric';
  const [text, setText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const trend = [...weights].reverse().flatMap((w) => (w.trend_weight_kg == null ? [] : [w.trend_weight_kg]));
  const latest = weights.find((w) => w.trend_weight_kg != null);

  async function save() {
    const value = parseNumber(text);
    if (value == null) return setError('Enter your weight.');
    setError(null);
    try {
      await forge.logWeight(system === 'imperial' ? lbToKg(value) : value);
      setText('');
      await onSaved();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Card>
      <AppText variant="label" tone="faint">
        Weight trend
      </AppText>
      {trend.length > 1 ? <Trend values={trend} label="Smoothed weight trend over the last weeks" /> : null}
      <AppText tone="muted">
        {latest?.trend_weight_kg != null
          ? `Trend ${formatMass(latest.trend_weight_kg, system)}. Daily weigh-ins swing with water and food; the trend is what counts.`
          : 'Log a few weigh-ins and a smoothed trend appears. One reading is never read as a change.'}
      </AppText>
      <NumberField label="Today's weigh-in" unit={system === 'imperial' ? 'lb' : 'kg'} value={text} onChangeText={setText} error={error} />
      <Button label="Save weigh-in" variant="secondary" onPress={() => void save()} disabled={!text} />
    </Card>
  );
}

const WAITING: Record<string, string> = {
  window_too_short: 'Keep logging: it needs at least two weeks of food logs and weigh-ins.',
  too_few_complete_days: 'Mark days as fully logged; too few complete days so far.',
  too_few_weigh_ins: 'Weigh in at least four times a week so the trend is reliable.',
};

function MaintenanceCard({ estimate, onChanged }: { estimate: Maintenance; onChanged: () => Promise<void> }) {
  const { preferences, setPreferences } = useSession();
  const [error, setError] = useState<string | null>(null);
  const kcal = (v: { value: number } | null | undefined) => (v ? `${Math.round(v.value)} kcal` : '–');

  async function decide(decision: 'approve' | 'ignore') {
    if (!estimate.id) return;
    try {
      await forge.decideMaintenance(estimate.id, decision);
      await onChanged();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  async function setAuto(on: boolean) {
    if (!preferences) return;
    try {
      setPreferences(await forge.savePreferences({ ...preferences, maintenance_auto_adjust: on }));
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Card>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <AppText variant="label" tone="faint">
          Maintenance estimate
        </AppText>
        <Pill label="Estimate" tone="estimate" />
      </View>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {estimate.status === 'insufficient_data' ? (
        <AppText tone="muted">{WAITING[estimate.insufficient_reason ?? ''] ?? estimate.wording}</AppText>
      ) : (
        <>
          <Row label="From your logs" value={kcal(estimate.observed_tdee_kcal)} />
          <Row label="From the formula" value={kcal(estimate.formula_tdee_kcal)} />
          <Row label="Blended" value={kcal(estimate.blended_tdee_kcal)} />
          <AppText variant="caption" tone="muted">
            {estimate.wording}
          </AppText>
        </>
      )}
      {estimate.flags.includes('fast_loss') ? (
        <Notice tone="warning" title="Losing faster than the safe rate">
          Your trend is dropping quicker than the weekly cap. Consider eating a little more.
        </Notice>
      ) : null}
      {estimate.status === 'proposed' ? (
        <>
          <Notice title="Suggested change">
            {`Change daily calories by ${estimate.proposed_change_pct?.toFixed(1)}% to about ${Math.round(estimate.proposed_calories_kcal ?? 0)} kcal. Nothing changes until you approve.`}
          </Notice>
          <Button label="Approve" onPress={() => void decide('approve')} />
          <Button label="Not now" variant="secondary" onPress={() => void decide('ignore')} />
        </>
      ) : null}
      {estimate.status === 'approved' || estimate.status === 'auto_applied' ? (
        <AppText tone="success">Applied. Your targets now use this estimate.</AppText>
      ) : null}
      {estimate.status === 'no_change' ? <AppText tone="muted">Your targets still fit. No change needed.</AppText> : null}
      {preferences ? (
        <Chips
          label="Apply weekly changes automatically"
          options={[
            { value: 'off', label: 'Off: I approve each' },
            { value: 'on', label: 'On' },
          ]}
          value={preferences.maintenance_auto_adjust ? 'on' : 'off'}
          onChange={(v) => v && void setAuto(v === 'on')}
        />
      ) : null}
    </Card>
  );
}

function HabitsCard({ habits, onSaved }: { habits: Awaited<ReturnType<typeof forge.habits>>; onSaved: () => Promise<void> }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function save(habit: 'steps' | 'sleep_hours') {
    const value = parseNumber(values[habit] ?? '');
    if (value == null) return;
    try {
      await forge.logHabit(habit, value);
      setValues((v) => ({ ...v, [habit]: '' }));
      await onSaved();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Card>
      <AppText variant="label" tone="faint">
        Steps and sleep
      </AppText>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {habits.map((h) => (
        <View key={h.habit} style={{ gap: 8 }}>
          <Row
            label={h.habit === 'steps' ? 'Steps' : 'Sleep'}
            value={`${h.today ?? '–'} of ${h.target_min.toLocaleString()}–${h.target_max.toLocaleString()}${h.habit === 'steps' ? '' : ' h'}`}
          />
          <AppText variant="caption" tone="muted">
            On target {h.days_on_target_7d} of the last 7 days
          </AppText>
          <NumberField
            label={h.habit === 'steps' ? 'Steps today' : 'Hours slept last night'}
            value={values[h.habit] ?? ''}
            onChangeText={(t) => setValues((v) => ({ ...v, [h.habit]: t }))}
            onSubmitEditing={() => void save(h.habit)}
            returnKeyType="done"
          />
        </View>
      ))}
    </Card>
  );
}

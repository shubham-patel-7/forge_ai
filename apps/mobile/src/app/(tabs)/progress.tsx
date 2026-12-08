import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { forge, type PersonalRecord } from '@/api/forge';
import { useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Card, Row } from '@/components/Card';
import { Chips, Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { Bars, RecordRow, Trend } from '@/features/progress';
import { words } from '@/features/training';
import { formatMass } from '@/lib/units';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

const WEEKS = 8;

async function loadProgress() {
  const [consistency, volume, records, recovery, readiness] = await Promise.all([
    forge.consistency(WEEKS),
    forge.volume(WEEKS),
    forge.records(),
    forge.recoveryLogs(14),
    forge.recoverySummary(),
  ]);
  return { consistency, volume, records, recovery: recovery.items, readiness };
}

function lifts(records: PersonalRecord[]) {
  const seen = new Map<string, string>();
  for (const r of records) if (r.record_type === 'e1rm') seen.set(r.exercise_id, r.exercise_name);
  return [...seen].map(([value, label]) => ({ value, label }));
}

export default function ProgressScreen() {
  const { colors } = useTheme();
  const { preferences } = useSession();
  const system = preferences?.unit_system ?? 'metric';
  const { data, error, loading, refreshing, reload } = useLoad(loadProgress);
  const [lift, setLift] = useState<string | null>(null);
  const [strength, setStrength] = useState<Awaited<ReturnType<typeof forge.strength>> | null>(null);

  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );
  const options = data ? lifts(data.records) : [];
  const chosen = lift ?? options[0]?.value ?? null;
  useEffect(() => {
    if (chosen) void forge.strength(chosen).then(setStrength, () => setStrength(null));
  }, [chosen]);

  const weeks = data?.consistency.weeks ?? [];
  const thisWeek = (data?.volume ?? [])
    .map((v) => ({ ...v, now: v.weekly.at(-1)?.value ?? 0 }))
    .filter((v) => v.unit === 'hard_sets')
    .sort((a, b) => b.now - a.now);
  const other = (data?.volume ?? []).filter((v) => v.unit !== 'hard_sets');

  return (
    <Screen eyebrow="Trends" title="Progress" refreshing={refreshing} onRefresh={() => void reload()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}

      {data ? (
        <Card>
          <AppText variant="label" tone="faint">
            Consistency · last {WEEKS} weeks
          </AppText>
          <Bars
            values={weeks.map((w) => w.value)}
            reference={data.consistency.planned_per_week}
            label={`Workouts per week: ${weeks.map((w) => w.value).join(', ')}`}
          />
          <AppText variant="caption" tone="muted">
            {data.consistency.planned_per_week
              ? `Dashed line: your plan, ${data.consistency.planned_per_week} a week. ${data.consistency.adherence_pct}% of planned sessions done.`
              : 'Workouts finished each week. Activate a programme to compare against a plan.'}
          </AppText>
        </Card>
      ) : null}

      {data ? (
        <Card>
          <AppText variant="label" tone="faint">
            Strength · estimated 1RM
          </AppText>
          {options.length === 0 ? (
            <AppText tone="muted">Log a loaded lift of 10 reps or fewer to see an estimate here.</AppText>
          ) : (
            <>
              <Chips label="Lift" options={options} value={chosen} onChange={setLift} />
              {strength && strength.points.length > 0 ? (
                <>
                  <Trend values={strength.points.map((p) => p.value)} label="Estimated one-rep max over time" />
                  <AppText variant="caption" tone="muted">
                    Latest {formatMass(strength.points.at(-1)!.value, system)} on {strength.points.at(-1)!.local_date}. An
                    estimate (Epley with reps in reserve), not a tested max.
                  </AppText>
                </>
              ) : (
                <AppText tone="muted">No estimate in the last 12 weeks.</AppText>
              )}
            </>
          )}
        </Card>
      ) : null}

      {data ? (
        <Card>
          <AppText variant="label" tone="faint">
            Hard sets this week, per muscle
          </AppText>
          {thisWeek.length === 0 && other.length === 0 ? <AppText tone="muted">Nothing logged yet.</AppText> : null}
          {thisWeek.map((v) => (
            <Row key={v.muscle_group} label={words(v.muscle_group)} value={`${v.now} of ${v.max_auto_suggested} max`} />
          ))}
          {other.map((v) => (
            <Row key={v.muscle_group} label={words(v.muscle_group)} value={`${v.weekly.at(-1)?.value ?? 0} ${v.unit}`} />
          ))}
          <AppText variant="caption" tone="faint">
            Completed working sets near failure. Secondary muscles count half. Warm-ups never count.
          </AppText>
        </Card>
      ) : null}

      {data ? (
        <Card>
          <AppText variant="label" tone="faint">
            Recovery · last 14 days
          </AppText>
          {data.readiness.short_sleep_flag ? (
            <Notice tone="warning" title="Short sleep keeps coming up">
              Several short nights this week. Sleep is the cheapest recovery there is.
            </Notice>
          ) : null}
          {data.readiness.avg_sleep_hours_7d != null ? (
            <Row label="Average sleep, 7 days" value={`${data.readiness.avg_sleep_hours_7d} h`} />
          ) : null}
          {data.recovery.length === 0 ? (
            <AppText tone="muted">Do the quick check on Home or before a workout to see it here.</AppText>
          ) : null}
          {data.recovery.map((r) => (
            <Row
              key={r.local_date}
              label={r.local_date}
              value={[
                r.sleep_hours != null ? `${r.sleep_hours} h` : null,
                r.fatigue != null ? `tired ${r.fatigue}/5` : null,
                r.soreness != null ? `sore ${r.soreness}/5` : null,
                r.readiness !== 'unknown' ? r.readiness : null,
              ]
                .filter(Boolean)
                .join(' · ')}
            />
          ))}
          <AppText variant="caption" tone="faint">
            Your own answers. Poor readiness trims sets and eases effort; it never cancels a session.
          </AppText>
        </Card>
      ) : null}

      {data ? (
        <Card>
          <AppText variant="label" tone="faint">
            Personal records
          </AppText>
          {data.records.length === 0 ? <AppText tone="muted">Your bests appear here after a workout.</AppText> : null}
          {data.records.map((r) => (
            <RecordRow key={`${r.set_log_id}-${r.record_type}`} record={r} system={system} showName />
          ))}
        </Card>
      ) : null}
    </Screen>
  );
}

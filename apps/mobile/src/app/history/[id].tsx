import { router, useLocalSearchParams } from 'expo-router';
import { ActivityIndicator, View } from 'react-native';

import { forge } from '@/api/forge';
import { useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Card, Pill } from '@/components/Card';
import { Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { describePrescription, words } from '@/features/training';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';
import { describeSet, formatSpan } from '@/workout/format';

/** A session exactly as it was performed. Editing the programme later never changes this. */
export default function HistoryDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors, space } = useTheme();
  const { preferences } = useSession();
  const system = preferences?.unit_system ?? 'metric';
  const { data, error, loading } = useLoad(() => forge.workout(id));

  return (
    <Screen eyebrow={data?.local_date ?? 'Workout'} title="Workout" onBack={() => router.back()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {data ? (
        <>
          <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            <Pill label={words(data.status)} tone={data.status === 'completed' ? 'success' : 'neutral'} />
            <Pill label={formatSpan(data.active_duration_s)} />
          </View>
          {data.exercises.map((e) => (
            <Card key={e.id}>
              <AppText variant="heading">{e.performed_exercise.name}</AppText>
              {e.performed_exercise.id !== e.planned_exercise.id ? (
                <AppText variant="caption" tone="faint">
                  Planned: {e.planned_exercise.name}
                  {e.substitution_reason ? ` · ${e.substitution_reason}` : ''}
                </AppText>
              ) : null}
              <AppText variant="caption" tone="muted">
                Prescribed then: {describePrescription(e.prescription_snapshot) || 'free choice'}
              </AppText>
              {e.skipped ? <AppText tone="muted">Skipped</AppText> : null}
              {e.pain_flag ? <Pill label="Pain flagged" tone="danger" /> : null}
              {e.sets.map((s, i) => (
                <AppText key={s.id}>
                  {s.set_type === 'warmup' ? 'Warm-up' : `Set ${i + 1}`}: {s.status === 'pending' ? 'Not logged' : describeSet(s, e.logging_modality, system)}
                </AppText>
              ))}
            </Card>
          ))}
        </>
      ) : null}
    </Screen>
  );
}

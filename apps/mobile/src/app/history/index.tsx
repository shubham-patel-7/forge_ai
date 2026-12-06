import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card } from '@/components/Card';
import { Notice } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { words } from '@/features/training';
import { formatMass } from '@/lib/units';
import { formatSpan } from '@/workout/format';
import { useTheme } from '@/theme';
import type { Schemas } from '@forge/api-client';

export default function History() {
  const { colors } = useTheme();
  const { preferences } = useSession();
  const [items, setItems] = useState<Schemas['WorkoutSummary'][] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (after?: string) => {
    try {
      const page = await forge.workoutHistory(after);
      setItems((old) => (after ? [...(old ?? []), ...page.items] : page.items));
      setCursor(page.next_cursor ?? null);
      setError(null);
    } catch (caught) {
      setError(describeError(caught));
    }
  }, []);
  useFocusEffect(useCallback(() => void load(), [load]));

  return (
    <Screen eyebrow="Train" title="History" onBack={() => router.back()}>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {!items && !error ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {items?.length === 0 ? <AppText tone="muted">No finished workouts yet.</AppText> : null}
      {items && items.length > 0 ? (
        <Card>
          {items.map((w) => (
            <NavRow
              key={w.id}
              icon={w.status === 'completed' ? 'checkmark-circle-outline' : 'time-outline'}
              label={`${w.local_date} · ${w.title ?? 'Workout'}`}
              detail={[
                w.status === 'completed' ? '' : words(w.status),
                formatSpan(w.active_duration_s),
                `${w.working_sets} working sets`,
                w.volume_kg != null ? formatMass(w.volume_kg, preferences?.unit_system ?? 'metric') : '',
              ]
                .filter(Boolean)
                .join(' · ')}
              onPress={() => router.push({ pathname: '/history/[id]', params: { id: w.id } })}
            />
          ))}
        </Card>
      ) : null}
      {cursor ? <Button label="Show more" variant="secondary" onPress={() => void load(cursor)} /> : null}
    </Screen>
  );
}

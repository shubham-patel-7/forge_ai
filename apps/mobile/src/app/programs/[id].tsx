import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Alert } from 'react-native';

import { forge, type Program } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill } from '@/components/Card';
import { Chips, Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { DaySlots, WEEKDAYS, words } from '@/features/training';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

export default function ProgramDetail() {
  const { colors } = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data, error, loading, reload } = useLoad<Program>(() => forge.program(id));
  const [week, setWeek] = useState<number | null>(1);
  const [actionError, setActionError] = useState<string | null>(null);

  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );

  const run = (action: () => Promise<unknown>) => {
    setActionError(null);
    action().catch((caught: unknown) => setActionError(describeError(caught)));
  };

  function confirmArchive() {
    Alert.alert('Remove this programme?', 'It disappears from your list. Past sessions are kept.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Remove', style: 'destructive', onPress: () => run(async () => {
        await forge.archiveProgram(id);
        router.back();
      }) },
    ]);
  }

  const current = data?.current_version.weeks.find((w) => w.week_number === week);
  return (
    <Screen eyebrow="Programme" title={data?.name ?? 'Programme'} onBack={() => router.back()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {actionError ? <Notice tone="warning">{actionError}</Notice> : null}
      {data ? (
        <>
          {data.status === 'active' ? (
            <Pill label="Active" tone="success" />
          ) : (
            <Button label="Make this my plan" onPress={() => run(async () => {
              await forge.activateProgram(id);
              await reload();
            })} />
          )}
          <Chips
            label="Week"
            options={data.current_version.weeks.map((w) => ({ value: w.week_number, label: String(w.week_number) }))}
            value={week}
            onChange={setWeek}
          />
          {current ? (
            <>
              <AppText variant="heading">
                {current.phase_name}
                {current.is_planned_deload ? ' · lighter week' : ''}
              </AppText>
              {current.focus ? <AppText tone="muted">{current.focus}</AppText> : null}
              {current.notes ? <Notice>{current.notes}</Notice> : null}
              {current.days.map((day) => (
                <Card key={day.id}>
                  <AppText variant="label" tone="faint">
                    {WEEKDAYS[day.day_index]} · {words(day.intensity_tag)}
                    {day.optional ? ' · optional' : ''}
                    {day.estimated_duration_min ? ` · about ${day.estimated_duration_min} min` : ''}
                  </AppText>
                  <AppText variant="heading">{day.title}</AppText>
                  <DaySlots day={day} />
                  {day.slots.length > 0 ? (
                    <Button
                      label="Edit this day"
                      variant="secondary"
                      onPress={() => router.push({ pathname: '/programs/edit', params: { id, week: String(week), day: String(day.day_index) } })}
                    />
                  ) : null}
                </Card>
              ))}
            </>
          ) : null}
          {data.attribution ? (
            <AppText variant="caption" tone="faint">
              {data.attribution}
            </AppText>
          ) : null}
          <AppText variant="caption" tone="faint">
            Version {data.current_version_number}. Editing makes a new version; older ones are kept.
          </AppText>
          <Button label="Remove programme" variant="secondary" onPress={confirmArchive} />
        </>
      ) : null}
    </Screen>
  );
}

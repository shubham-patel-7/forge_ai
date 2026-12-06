import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Alert } from 'react-native';

import { forge, type Exercise } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Row } from '@/components/Card';
import { Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { DraftTag, words } from '@/features/training';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

export default function ExerciseDetail() {
  const { colors } = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data, error, loading, reload } = useLoad<Exercise>(() => forge.exercise(id));
  const [actionError, setActionError] = useState<string | null>(null);

  const run = (action: () => Promise<unknown>) => {
    setActionError(null);
    action().catch((caught: unknown) => setActionError(describeError(caught)));
  };

  function confirmDelete() {
    Alert.alert('Delete this exercise?', 'Programmes that already use it keep showing it.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Delete', style: 'destructive', onPress: () => run(async () => {
        await forge.deleteExercise(id);
        router.back();
      }) },
    ]);
  }

  return (
    <Screen eyebrow="Exercise" title={data?.name ?? 'Exercise'} onBack={() => router.back()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
      {data ? (
        <>
          <DraftTag exercise={data} />
          <Card>
            <Row label="Muscles" value={data.primary_muscles.map(words).join(', ')} />
            <Row label="Equipment" value={data.equipment.map(words).join(', ') || 'None'} />
            <Row label="Movement" value={words(data.primary_pattern)} />
            <Row label="Sides" value={data.laterality === 'unilateral' ? 'One at a time' : 'Both'} />
          </Card>
          {data.cues.length > 0 || data.setup || data.bracing ? (
            <Card>
              {data.cues.map((cue) => (
                <AppText key={cue}>• {cue}</AppText>
              ))}
              {data.setup ? <AppText tone="muted">Setup: {data.setup}</AppText> : null}
              {data.bracing ? <AppText tone="muted">Breathing: {data.bracing}</AppText> : null}
              {data.common_mistakes.map((mistake) => (
                <AppText key={mistake} tone="muted">
                  Common mistake: {mistake}
                </AppText>
              ))}
            </Card>
          ) : null}
          <Button
            label={data.is_favourite ? 'Remove from favourites' : 'Add to favourites'}
            variant="secondary"
            onPress={() => run(async () => {
              await forge.setFavourite(id, !data.is_favourite);
              await reload();
            })}
          />
          {data.is_custom ? <Button label="Delete" variant="secondary" onPress={confirmDelete} /> : null}
          {data.attribution ? (
            <AppText variant="caption" tone="faint">
              {data.attribution}
            </AppText>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}

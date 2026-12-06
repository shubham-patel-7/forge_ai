import { useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type Alternative, type ExerciseSummary } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Pill } from '@/components/Card';
import { Checkbox, Notice } from '@/components/Form';
import { words } from '@/features/training';
import { useTheme } from '@/theme';
import type { LocalExercise } from '@/workout/model';
import * as run from '@/workout/runtime';
import type { Schemas } from '@forge/api-client';

interface Props {
  sessionId: string;
  exercise: LocalExercise;
  onSwap: (to: ExerciseSummary, reason: string) => void;
  onClose: () => void;
}

const FIDELITY: Record<Alternative['fidelity'], { label: string; tone: 'success' | 'accent' | 'neutral' }> = {
  close: { label: 'Close match', tone: 'success' },
  partial: { label: 'Partial match', tone: 'accent' },
  loose: { label: 'Loose match', tone: 'neutral' },
};

/** "Equipment unavailable": ask what is missing, then offer ranked, labelled swaps (needs a connection). */
export function Alternatives({ sessionId, exercise, onSwap, onClose }: Props) {
  const { colors, space } = useTheme();
  const needs = exercise.performed.equipment;
  const [missing, setMissing] = useState<string[]>(needs);
  const [result, setResult] = useState<Schemas['AlternativesResponse'] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function find(slugs: string[]) {
    setBusy(true);
    setError(null);
    try {
      setResult(
        await forge.alternatives({
          exercise_id: exercise.performed.id,
          workout_session_id: sessionId,
          unavailable_equipment: [...new Set([...run.missingToday(sessionId), ...slugs])],
          limit: 5,
        }),
      );
    } catch (caught) {
      setError(`${describeError(caught)} Finding alternatives needs a connection; Skip or the library search still work.`);
    } finally {
      setBusy(false);
    }
  }

  function swap(to: ExerciseSummary) {
    const what = missing.length ? missing.map(words).join(', ') : 'space or equipment';
    onSwap(to, `Equipment unavailable: ${what}`);
    if (missing.length) void run.markMissing(sessionId, missing);
  }

  if (!result) {
    return (
      <View style={{ gap: space.md }}>
        <AppText variant="heading">{"What can't you use right now?"}</AppText>
        {needs.length === 0 ? (
          <AppText tone="muted">This one needs no equipment. Alternatives will still be ranked for you.</AppText>
        ) : (
          needs.map((slug) => (
            <Checkbox
              key={slug}
              checked={missing.includes(slug)}
              accessibilityLabel={words(slug)}
              onChange={() => setMissing((m) => (m.includes(slug) ? m.filter((s) => s !== slug) : [...m, slug]))}
            >
              <AppText>{words(slug)}</AppText>
            </Checkbox>
          ))
        )}
        {error ? <Notice tone="warning">{error}</Notice> : null}
        {busy ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Finding alternatives" /> : null}
        <Button label="Find alternatives" disabled={busy} onPress={() => void find(missing)} />
        <Button label="Back" variant="secondary" onPress={onClose} />
      </View>
    );
  }

  return (
    <View style={{ gap: space.md }}>
      {result.status === 'no_comparable_option' ? (
        <Notice tone="warning">
          Nothing you can use right now is a fair swap for {exercise.performed.name}. You can skip it today
          {result.closest_regression ? ', or do the easier step below' : ''}.
        </Notice>
      ) : (
        <AppText variant="heading">Swap {exercise.performed.name} for</AppText>
      )}
      {result.alternatives.map((alt) => (
        <View key={alt.exercise.id} style={{ gap: space.xs, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.md }}>
          <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            <Pill label={FIDELITY[alt.fidelity].label} tone={FIDELITY[alt.fidelity].tone} />
            {alt.expert_reviewed ? <Pill label="Coach reviewed" tone="success" /> : null}
          </View>
          <AppText variant="heading">{alt.exercise.name}</AppText>
          <AppText tone="muted">{alt.explanation}</AppText>
          {alt.differences.map((d) => (
            <AppText key={d} variant="caption" tone="faint">
              · {d}
            </AppText>
          ))}
          <Button label={`Swap to ${alt.exercise.name}`} variant="secondary" onPress={() => swap(alt.exercise)} />
        </View>
      ))}
      {result.status === 'no_comparable_option' && result.closest_regression ? (
        <Button label={`Do ${result.closest_regression.name} instead`} variant="secondary" onPress={() => swap(result.closest_regression!)} />
      ) : null}
      <Button label="Back" variant="secondary" onPress={onClose} />
    </View>
  );
}

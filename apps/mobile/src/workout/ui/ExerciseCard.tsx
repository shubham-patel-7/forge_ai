import { useEffect, useState } from 'react';
import { Pressable, View } from 'react-native';

import type { ExerciseSummary, Recommendation } from '@/api/forge';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill } from '@/components/Card';
import { Checkbox, Notice } from '@/components/Form';
import { describePrescription, DraftTag } from '@/features/training';
import type { UnitSystem } from '@/lib/units';
import { useTheme } from '@/theme';
import { draftFrom, type Draft } from '@/workout/entry';
import { describeSet } from '@/workout/format';
import { exerciseDone, type LocalExercise, type SetLog } from '@/workout/model';
import * as run from '@/workout/runtime';
import type { Schemas } from '@forge/api-client';

import { Alternatives } from './Alternatives';
import { Picker } from './Picker';
import { SetRow } from './SetRow';

interface Props {
  sessionId: string;
  exercise: LocalExercise;
  open: boolean;
  first: boolean;
  last: boolean;
  system: UnitSystem;
  disabled: boolean;
  onToggle: () => void;
}

const WORKING = ['working', 'drop', 'failure'];
const ACTION_LABEL: Record<Recommendation['action'], string> = {
  increase: 'add load',
  hold: 'repeat',
  reduce: 'lighten',
  add_reps: 'add reps',
  change_sets: 'change sets',
  deload_flag: 'ease off',
  blocked_pain: 'paused for pain',
  insufficient_data: 'no data yet',
};
// Lifts where a bar can pin you: bench and squat (science spec §2.3). Deadlifts can be dropped.
const PINNABLE = ['horizontal_push', 'squat'];

export function ExerciseCard({ sessionId, exercise, open, first, last, system, disabled, onToggle }: Props) {
  const { space } = useTheme();
  const [previous, setPrevious] = useState<Schemas['LastPerformance'] | null>(null);
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [mode, setMode] = useState<'actions' | 'search' | 'alternatives'>('actions');
  const [spotterSeen, setSpotterSeen] = useState(() => run.spotterAcknowledged(sessionId));
  const needsSpotterNote =
    !spotterSeen &&
    exercise.performed.rir_floor > 0 &&
    exercise.performed.equipment.includes('barbell') &&
    PINNABLE.includes(exercise.performed.primary_pattern);
  const done = exerciseDone(exercise);
  const swapped = exercise.performed.id !== exercise.planned.id;

  useEffect(() => {
    void run.lastPerformance(exercise.performed.id).then(setPrevious);
    void run.recommendation(exercise.performed.id).then(setRec);
  }, [exercise.performed.id]);

  const sets = [...exercise.sets].sort((a, b) => a.set_index - b.set_index);
  const warmups = sets.filter((s) => s.set_type === 'warmup');
  const working = sets.filter((s) => WORKING.includes(s.set_type));
  const finished = working.filter((s) => s.status !== 'pending').length;

  /** Start from the set just before this one, else from last time. A starting point, not advice. */
  function suggest(set: SetLog): Draft {
    const earlier = [...sets].reverse().find((s) => s.set_index < set.set_index && s.status === 'completed' && s.set_type === set.set_type);
    if (earlier) return draftFrom(earlier, system);
    const past = previous?.sets.filter((s) => WORKING.includes(s.set_type));
    const match = past?.[Math.min(working.indexOf(set), (past?.length ?? 1) - 1)];
    return match && set.set_type !== 'warmup' ? draftFrom(match, system) : {};
  }

  function row(set: SetLog, label: string) {
    return (
      <SetRow
        key={set.id}
        set={set}
        label={label}
        exercise={exercise}
        system={system}
        suggestion={suggest(set)}
        disabled={disabled}
        onLog={(patch) => {
          // Rest starts after the set is saved, so the timer can never overwrite it.
          void run.editSet(exercise.id, set.id, patch).then(() => {
            if (WORKING.includes(set.set_type) && exercise.prescription.rest_s) {
              return run.beginRest(exercise.prescription.rest_s, exercise.performed.name);
            }
          });
        }}
        onSkip={() => void run.editSet(exercise.id, set.id, { status: 'skipped' })}
        onReopen={() => void run.editSet(exercise.id, set.id, { status: 'pending' })}
        onRemove={() => void run.removeSet(exercise.id, set.id)}
      />
    );
  }

  return (
    <Card>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${exercise.performed.name}, ${open ? 'collapse' : 'open'}`}
        accessibilityState={{ expanded: open }}
        onPress={onToggle}
        style={{ gap: space.xs }}
      >
        <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
          {done ? <Pill label={exercise.skipped ? 'Skipped' : 'Done'} tone="success" /> : <Pill label={`${finished}/${Math.max(working.length, 1)} sets`} />}
          {exercise.pain ? <Pill label="Pain flagged" tone="danger" /> : null}
          {exercise.quality ? <Pill label="Quality over fatigue" tone="accent" /> : null}
        </View>
        <AppText variant="heading">{exercise.performed.name}</AppText>
        {swapped ? (
          <AppText variant="caption" tone="faint">
            Swapped from {exercise.planned.name}
            {exercise.reason ? ` · ${exercise.reason}` : ''}
          </AppText>
        ) : null}
        <AppText tone="muted">{describePrescription(exercise.prescription)}</AppText>
        <DraftTag exercise={exercise.performed as ExerciseSummary} />
      </Pressable>

      {open ? (
        <View style={{ gap: space.md }}>
          {needsSpotterNote ? (
            <Notice tone="warning">
              Heavy {exercise.performed.name.toLowerCase()}: set safety pins or arms just below the bottom of the
              lift, or have a spotter. Sets to failure stay off for this lift in the app.
            </Notice>
          ) : null}
          {needsSpotterNote ? (
            <Button
              label="Got it"
              variant="secondary"
              onPress={() => {
                run.acknowledgeSpotter(sessionId);
                setSpotterSeen(true);
              }}
            />
          ) : null}
          {exercise.prescription.notes ? (
            <AppText variant="caption" tone="warning">
              {exercise.prescription.notes}
            </AppText>
          ) : null}
          {rec ? (
            <View style={{ gap: space.xs }}>
              <View style={{ flexDirection: 'row' }}>
                <Pill label={`Suggested: ${ACTION_LABEL[rec.action]}`} tone="accent" />
              </View>
              <AppText variant="caption" tone="muted">
                {rec.reason}
              </AppText>
            </View>
          ) : null}
          {previous ? (
            <AppText variant="caption" tone="muted">
              Last time ({previous.local_date}):{' '}
              {previous.sets
                .filter((s) => WORKING.includes(s.set_type) && s.status === 'completed')
                .map((s) => describeSet(s, exercise.modality, system))
                .join(' | ') || 'no completed sets'}
            </AppText>
          ) : null}
          {exercise.skipped ? (
            <Button label="Undo skip" variant="secondary" disabled={disabled} onPress={() => void run.skipExercise(exercise.id, false)} />
          ) : (
            <>
              {warmups.length > 0 ? (
                <AppText variant="caption" tone="faint">
                  Warm-ups are kept apart and never count towards volume.
                </AppText>
              ) : null}
              {warmups.map((s, i) => row(s, `Warm-up ${i + 1}`))}
              {working.map((s, i) => row(s, `Set ${i + 1}`))}
              {exercise.quality ? (
                <AppText variant="caption" tone="faint">
                  Stop when speed or height drops. No reps-in-reserve or failure on this work.
                </AppText>
              ) : null}
              <View style={{ flexDirection: 'row', gap: space.md, flexWrap: 'wrap' }}>
                <Button label="Add set" variant="secondary" disabled={disabled} onPress={() => void run.addSet(exercise.id, 'working')} />
                <Button label="Add warm-up" variant="secondary" disabled={disabled} onPress={() => void run.addSet(exercise.id, 'warmup')} />
              </View>
            </>
          )}
          <Checkbox checked={exercise.pain} onChange={(v) => void run.flagPain(exercise.id, v)} accessibilityLabel="This hurt, not just hard">
            <AppText>This hurt (pain, not effort or soreness)</AppText>
          </Checkbox>
          {exercise.pain ? (
            <AppText variant="caption" tone="warning">
              Noted. This exercise will not be progressed. If pain keeps coming back, see a clinician.
            </AppText>
          ) : null}
          {mode === 'search' ? (
            <Picker
              askReason
              onClose={() => setMode('actions')}
              onPick={(to, reason) => {
                setMode('actions');
                void run.swapExercise(exercise.id, to, reason);
              }}
            />
          ) : mode === 'alternatives' ? (
            <Alternatives
              sessionId={sessionId}
              exercise={exercise}
              onClose={() => setMode('actions')}
              onSwap={(to, reason) => {
                setMode('actions');
                void run.swapExercise(exercise.id, to, reason);
              }}
            />
          ) : (
            <View style={{ flexDirection: 'row', gap: space.md, flexWrap: 'wrap' }}>
              <Button label="Equipment unavailable" variant="secondary" disabled={disabled} onPress={() => setMode('alternatives')} />
              <Button label="Swap" variant="secondary" disabled={disabled} onPress={() => setMode('search')} />
              {!exercise.skipped ? (
                <Button label="Skip exercise" variant="secondary" disabled={disabled} onPress={() => void run.skipExercise(exercise.id, true)} />
              ) : null}
              <Button label="Move up" variant="secondary" disabled={disabled || first} onPress={() => void run.moveExercise(exercise.id, -1)} />
              <Button label="Move down" variant="secondary" disabled={disabled || last} onPress={() => void run.moveExercise(exercise.id, 1)} />
            </View>
          )}
        </View>
      ) : null}
    </Card>
  );
}

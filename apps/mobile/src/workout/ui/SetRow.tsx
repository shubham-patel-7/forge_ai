import * as Haptics from 'expo-haptics';
import { useState } from 'react';
import { View } from 'react-native';

import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { Checkbox, Chips, NumberField } from '@/components/Form';
import type { UnitSystem } from '@/lib/units';
import { useTheme } from '@/theme';
import {
  allowsFailure,
  asksRir,
  buildPatch,
  draftFrom,
  fieldsFor,
  rirChoices,
  type Draft,
} from '@/workout/entry';
import { describeSet } from '@/workout/format';
import type { LocalExercise, SetLog } from '@/workout/model';

interface Props {
  set: SetLog;
  label: string;
  exercise: LocalExercise;
  system: UnitSystem;
  /** What to start the fields with: the set before this one, or last time. */
  suggestion: Draft;
  disabled: boolean;
  onLog: (patch: Parameters<typeof import('@/workout/runtime').editSet>[2]) => void;
  onSkip: () => void;
  onReopen: () => void;
  onRemove: () => void;
}

export function SetRow({ set, label, exercise, system, suggestion, disabled, onLog, onSkip, onReopen, onRemove }: Props) {
  const { colors, space } = useTheme();
  const [draft, setDraft] = useState<Draft>(() => ({ ...suggestion, ...draftFrom(set, system) }));
  const [rir, setRir] = useState<number | null>(set.rir ?? null);
  const [failure, setFailure] = useState(set.set_type === 'failure');
  const [error, setError] = useState<string | null>(null);
  const modality = exercise.modality;
  const ctx = { system, quality: exercise.quality, setType: set.set_type, rirFloor: exercise.performed.rir_floor };

  if (set.status !== 'pending') {
    return (
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48 }}>
        <View style={{ flex: 1 }}>
          <AppText variant="caption" tone="faint">
            {label}
          </AppText>
          <AppText variant="bodyStrong" tone={set.status === 'skipped' ? 'muted' : 'default'}>
            {set.status === 'completed' ? '✓ ' : ''}
            {describeSet(set, modality, system)}
          </AppText>
        </View>
        <Button label="Edit" variant="secondary" disabled={disabled} onPress={onReopen} />
      </View>
    );
  }

  function log() {
    const built = buildPatch(modality, draft, ctx);
    if (!built.patch) return setError(built.error ?? 'Check the numbers.');
    setError(null);
    void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    const showsRir = asksRir(modality, ctx);
    onLog({
      ...built.patch,
      rir: showsRir && !failure ? rir : null,
      set_type: failure ? 'failure' : set.set_type,
      status: 'completed',
    });
  }

  return (
    <View style={{ gap: space.md, paddingVertical: space.sm }}>
      <AppText variant="label" tone="muted">
        {label}
      </AppText>
      <View style={{ flexDirection: 'row', gap: space.md, flexWrap: 'wrap' }}>
        {fieldsFor(modality, ctx).map((spec) => (
          <View key={spec.key} style={{ flexGrow: 1, flexBasis: 120 }}>
            <NumberField
              label={spec.label}
              unit={spec.unit}
              optional={spec.optional}
              value={draft[spec.key] ?? ''}
              onChangeText={(text) => setDraft({ ...draft, [spec.key]: text })}
              editable={!disabled}
            />
          </View>
        ))}
      </View>
      {asksRir(modality, ctx) && !failure ? (
        <Chips
          label="Reps left in the tank"
          optional
          options={rirChoices(ctx.rirFloor).map((n) => ({ value: n, label: n === 4 ? '4+' : String(n) }))}
          value={rir}
          onChange={setRir}
        />
      ) : null}
      {asksRir(modality, ctx) && allowsFailure(ctx) ? (
        <Checkbox checked={failure} onChange={setFailure} accessibilityLabel="Taken to failure">
          <AppText>Taken to failure</AppText>
        </Checkbox>
      ) : null}
      {error ? (
        <AppText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </AppText>
      ) : null}
      <Button label="Log set" disabled={disabled} onPress={log} />
      <View style={{ flexDirection: 'row', gap: space.md }}>
        <View style={{ flex: 1 }}>
          <Button label="Skip set" variant="secondary" disabled={disabled} onPress={onSkip} />
        </View>
        <View style={{ flex: 1 }}>
          <Button label="Remove set" variant="secondary" disabled={disabled} onPress={onRemove} />
        </View>
      </View>
      <View style={{ height: 1, backgroundColor: colors.border }} />
    </View>
  );
}

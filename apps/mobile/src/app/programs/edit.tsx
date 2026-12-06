import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type ExerciseSummary, type Program } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card } from '@/components/Card';
import { Notice, TextField } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { StepScreen } from '@/components/StepScreen';
import { draftSlot, move, newSlot, toWrite, withExercise, type DraftSlot } from '@/features/editProgram';
import { describePrescription, WEEKDAYS } from '@/features/training';
import { useTheme } from '@/theme';

/** Replace, reorder, add and remove the exercises of one day. Saving makes a new version. */
export default function EditDay() {
  const { colors, space } = useTheme();
  const params = useLocalSearchParams<{ id: string; week: string; day: string }>();
  const weekNumber = Number(params.week);
  const dayIndex = Number(params.day);
  const [program, setProgram] = useState<Program | null>(null);
  const [slots, setSlots] = useState<DraftSlot[]>([]);
  // null = not picking; -1 = adding; otherwise the position being replaced
  const [picking, setPicking] = useState<number | null>(null);
  const [q, setQ] = useState('');
  const [found, setFound] = useState<ExerciseSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    forge
      .program(params.id)
      .then((loaded) => {
        if (!active) return;
        const day = loaded.current_version.weeks.find((w) => w.week_number === weekNumber)?.days.find((d) => d.day_index === dayIndex);
        setProgram(loaded);
        setSlots(day?.slots.map(draftSlot) ?? []);
      })
      .catch((caught: unknown) => active && setError(describeError(caught)));
    return () => {
      active = false;
    };
  }, [params.id, weekNumber, dayIndex]);

  useEffect(() => {
    if (picking === null) return;
    let active = true;
    const timer = setTimeout(() => {
      forge
        .exercises({ q, available_only: true })
        .then((page) => active && setFound(page.items))
        .catch((caught: unknown) => active && setError(describeError(caught)));
    }, 250);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [picking, q]);

  function pick(exercise: ExerciseSummary) {
    setSlots((list) =>
      picking === -1
        ? [...list, newSlot(exercise, `new-${exercise.id}-${list.length}`)]
        : list.map((slot, i) => (i === picking ? withExercise(slot, exercise) : slot)),
    );
    setPicking(null);
    setQ('');
  }

  async function save() {
    if (!program) return;
    setBusy(true);
    setError(null);
    try {
      await forge.editProgram(program.id, toWrite(program, weekNumber, dayIndex, slots));
      router.back();
    } catch (caught) {
      setError(describeError(caught));
      setBusy(false);
    }
  }

  if (picking !== null) {
    return (
      <StepScreen title="Choose an exercise" intro="Showing what your equipment allows." primary={{ label: 'Cancel', onPress: () => setPicking(null) }}>
        {error ? <Notice tone="danger">{error}</Notice> : null}
        <TextField label="Search" value={q} onChangeText={setQ} autoCorrect={false} />
        <Card>
          {found.map((exercise) => (
            <NavRow key={exercise.id} icon="barbell-outline" label={exercise.name} onPress={() => pick(exercise)} />
          ))}
        </Card>
      </StepScreen>
    );
  }

  return (
    <StepScreen
      title={`Week ${weekNumber}, ${WEEKDAYS[dayIndex] ?? ''}`}
      intro="Changes apply to this day of this week only."
      primary={{ label: 'Save as new version', onPress: () => void save(), busy, disabled: !program }}
      onBack={() => router.back()}
    >
      {error ? <Notice tone="warning">{error}</Notice> : null}
      {!program && !error ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {slots.map((slot, index) => (
        <Card key={slot.key}>
          <AppText variant="caption" tone="faint">
            {slot.intent}
          </AppText>
          <AppText variant="bodyStrong">{slot.exercise?.name ?? 'No suitable exercise'}</AppText>
          <AppText tone="muted">{describePrescription(slot.prescription)}</AppText>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
            <Button label="Replace" variant="secondary" onPress={() => setPicking(index)} />
            <Button label="Up" variant="secondary" disabled={index === 0} onPress={() => setSlots((l) => move(l, index, -1))} />
            <Button label="Down" variant="secondary" disabled={index === slots.length - 1} onPress={() => setSlots((l) => move(l, index, 1))} />
            <Button label="Remove" variant="secondary" onPress={() => setSlots((l) => l.filter((_, i) => i !== index))} />
          </View>
        </Card>
      ))}
      <Button label="Add exercise" variant="secondary" onPress={() => setPicking(-1)} />
    </StepScreen>
  );
}

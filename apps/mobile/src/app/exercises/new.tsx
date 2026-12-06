import { router } from 'expo-router';
import { useState } from 'react';

import { forge, type LoggingModality } from '@/api/forge';
import { describeError } from '@/auth/session';
import { Chips, Notice, TextField } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { words } from '@/features/training';

const MODALITIES: { value: LoggingModality; label: string }[] = [
  { value: 'load_reps', label: 'Weight × reps' },
  { value: 'bodyweight_reps', label: 'Reps' },
  { value: 'timed', label: 'Time' },
];
const PATTERNS = ['horizontal_push', 'vertical_push', 'horizontal_pull', 'vertical_pull', 'squat', 'hinge', 'lunge', 'carry', 'core'];
const MUSCLES = ['chest', 'lats', 'upper_back', 'front_delts', 'biceps', 'triceps', 'quads', 'glutes', 'hamstrings', 'calves', 'abs'];
const options = (slugs: string[]) => slugs.map((s) => ({ value: s, label: words(s) }));

export default function NewExercise() {
  const [name, setName] = useState('');
  const [modality, setModality] = useState<LoggingModality | null>('load_reps');
  const [pattern, setPattern] = useState<string | null>(null);
  const [muscle, setMuscle] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = name.trim().length >= 2 && modality && pattern && muscle;

  async function save() {
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      await forge.createExercise({
        name: name.trim(),
        logging_modality: modality,
        primary_pattern: pattern,
        muscles: [{ muscle, activation: 1, role: 'primary' }],
        equipment: [],
        laterality: 'bilateral',
      });
      router.back();
    } catch (caught) {
      setError(describeError(caught));
      setBusy(false);
    }
  }

  return (
    <StepScreen
      title="Your own exercise"
      intro="Only you can see it. FORGE never picks it for you automatically."
      primary={{ label: 'Save', onPress: () => void save(), busy, disabled: !ready }}
      onBack={() => router.back()}
    >
      {error ? <Notice tone="warning">{error}</Notice> : null}
      <TextField label="Name" value={name} onChangeText={setName} maxLength={120} />
      <Chips label="Logged as" options={MODALITIES} value={modality} onChange={setModality} />
      <Chips label="Movement" options={options(PATTERNS)} value={pattern} onChange={setPattern} />
      <Chips label="Main muscle" options={options(MUSCLES)} value={muscle} onChange={setMuscle} />
    </StepScreen>
  );
}

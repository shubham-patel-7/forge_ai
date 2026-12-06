import { router } from 'expo-router';
import { useState } from 'react';
import { Alert } from 'react-native';

import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { Chips, Notice } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';

const CATEGORIES = [
  { value: 'strength', label: 'Strength' },
  { value: 'hypertrophy', label: 'Muscle' },
  { value: 'fat_loss', label: 'Lean and strong' },
  { value: 'general_fitness', label: 'General fitness' },
  { value: 'athletic', label: 'Athletic' },
  { value: 'mobility', label: 'Mobility' },
];

export default function Generate() {
  const { profile } = useSession();
  const [category, setCategory] = useState<string | null>(null);
  const [days, setDays] = useState<number | null>(profile?.training_days_per_week ?? 3);
  const [minutes, setMinutes] = useState<number | null>(profile?.session_duration_min ?? 60);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function build() {
    if (!profile || !days || !minutes) return;
    setBusy(true);
    setError(null);
    try {
      const result = await forge.generateProgram({
        goal: profile.primary_goal,
        category,
        experience_level: profile.experience_level,
        days_per_week: days,
        session_duration_min: minutes,
        duration_weeks: 4,
      });
      if (result.adjustments.length > 0) Alert.alert('What was adjusted', result.adjustments.join('\n\n'));
      router.replace({ pathname: '/programs/[id]', params: { id: result.program.id } });
    } catch (caught) {
      setError(describeError(caught));
      setBusy(false);
    }
  }

  return (
    <StepScreen
      title="Build a plan"
      intro="A 4-week plan from your equipment, limitations and experience. The last week is lighter."
      primary={{ label: 'Build', onPress: () => void build(), busy, disabled: !days || !minutes }}
      onBack={() => router.back()}
    >
      {error ? <Notice tone="warning">{error}</Notice> : null}
      <Chips label="Focus" optional options={CATEGORIES} value={category} onChange={setCategory} />
      <Chips label="Days a week" options={[2, 3, 4, 5, 6].map((v) => ({ value: v, label: String(v) }))} value={days} onChange={setDays} />
      <Chips label="Minutes per session" options={[30, 45, 60, 75, 90].map((v) => ({ value: v, label: String(v) }))} value={minutes} onChange={setMinutes} />
    </StepScreen>
  );
}

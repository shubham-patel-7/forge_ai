import { router } from 'expo-router';
import { useState } from 'react';

import { forge } from '@/api/forge';
import { describeError, useSession, useSignOut } from '@/auth/session';
import { Notice, NumberField } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { heightCm, TOTAL_STEPS, useDraft, weightKg } from '@/onboarding/draft';
import { BasicsFields } from '@/onboarding/fields';

export default function Basics() {
  const { preferences, setPreferences } = useSession();
  const signOut = useSignOut();
  const { draft, update } = useDraft();
  const [showErrors, setShowErrors] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const weight = weightKg(draft);
  const valid = heightCm(draft) !== null && weight !== null && draft.sex !== null;

  async function next() {
    setShowErrors(true);
    if (!valid || weight === null) return;
    setBusy(true);
    setError(null);
    try {
      // Saved as today's weigh-in: weight lives in one place only.
      await forge.logWeight(weight);
      if (preferences && preferences.unit_system !== draft.unitSystem) {
        setPreferences(await forge.savePreferences({ ...preferences, unit_system: draft.unitSystem }));
      }
      router.push('/health-check');
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepScreen
      step={{ current: 1, total: TOTAL_STEPS }}
      title="The basics"
      intro="These are used to estimate your energy needs. You can change any of them later."
      primary={{ label: 'Continue', onPress: () => void next(), busy }}
      secondary={{ label: 'Sign out', onPress: signOut }}
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <BasicsFields showErrors={showErrors} />
      <NumberField
        label="Weight today"
        unit={draft.unitSystem === 'metric' ? 'kg' : 'lb'}
        value={draft.weight}
        onChangeText={(text) => update({ weight: text })}
        error={
          showErrors && weight === null
            ? draft.unitSystem === 'metric'
              ? 'Enter a weight between 25 and 400 kg.'
              : 'Enter a weight between 56 and 880 lb.'
            : null
        }
      />
      {showErrors && draft.sex === null ? <Notice tone="warning">Choose an energy equation to continue.</Notice> : null}
    </StepScreen>
  );
}

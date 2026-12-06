import { router } from 'expo-router';
import { useEffect, useState } from 'react';

import { ApiError } from '@/api/client';
import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { Notice } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { DraftProvider, draftFromProfile, toProfile, useDraft } from '@/onboarding/draft';
import { BasicsFields, GoalFields, TrainingFields } from '@/onboarding/fields';

function Editor() {
  const { profile, preferences, setPreferences, reload } = useSession();
  const { draft } = useDraft();
  const [showErrors, setShowErrors] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void forge
      .screening()
      .then((results) => {
        if (active && results.some((r) => r.restrictions.includes('no_weight_loss_goal'))) {
          setBlocked('Not available right now, based on your answers to the food and body-image questions.');
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  if (!profile) return null;
  const next = toProfile(draft, profile.date_of_birth, profile.timezone);

  async function save() {
    setShowErrors(true);
    if (!next) return;
    setBusy(true);
    setError(null);
    try {
      await forge.saveProfile(next);
      if (preferences && preferences.unit_system !== draft.unitSystem) {
        setPreferences(await forge.savePreferences({ ...preferences, unit_system: draft.unitSystem }));
      }
      await reload();
      router.back();
    } catch (caught) {
      // A refused goal is a safety decision, not a failure: show the server's own wording.
      setError(caught instanceof ApiError ? caught.message : describeError(caught));
      setBusy(false);
    }
  }

  return (
    <StepScreen
      title="Profile"
      intro="Changes update your estimates straight away."
      primary={{ label: 'Save', onPress: () => void save(), busy }}
      onBack={() => router.back()}
    >
      {error ? (
        <Notice tone="warning" title="That could not be saved">
          {error}
        </Notice>
      ) : null}
      {showErrors && !next ? <Notice tone="warning">Check the highlighted answers.</Notice> : null}
      <BasicsFields showErrors={showErrors} />
      <TrainingFields showErrors={showErrors} />
      <GoalFields weightLossBlocked={blocked} />
    </StepScreen>
  );
}

export default function ProfileSettings() {
  const { profile, preferences } = useSession();
  if (!profile) return null;
  return (
    <DraftProvider initial={draftFromProfile(profile, preferences?.unit_system ?? 'metric')}>
      <Editor />
    </DraftProvider>
  );
}

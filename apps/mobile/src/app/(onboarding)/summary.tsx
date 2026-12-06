import { router } from 'expo-router';
import { useState } from 'react';

import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Card, Row } from '@/components/Card';
import { Notice } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { formatLength, formatMass } from '@/lib/units';
import { heightCm, TOTAL_STEPS, toProfile, trainingAgeMonths, useDraft, weightKg } from '@/onboarding/draft';
import { LABELS, REGION_CUTOFFS } from '@/onboarding/fields';

const NOT_SET = 'Not set';

export default function Summary() {
  const { registered, preferences, setPreferences, reload } = useSession();
  const { draft } = useDraft();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const profile = registered ? toProfile(draft, registered.date_of_birth, registered.timezone) : null;
  const height = heightCm(draft);
  const weight = weightKg(draft);
  const months = trainingAgeMonths(draft) ?? 0;

  async function finish() {
    if (!profile) return;
    setBusy(true);
    setError(null);
    try {
      if (preferences && draft.region) {
        const cutoffs = REGION_CUTOFFS[draft.region];
        if (preferences.bmi_cutoff_set !== cutoffs) {
          setPreferences(await forge.savePreferences({ ...preferences, bmi_cutoff_set: cutoffs }));
        }
      }
      await forge.saveProfile(profile);
      await reload(); // the session becomes "ready" and the app moves to Home
    } catch (caught) {
      setError(describeError(caught));
      setBusy(false);
    }
  }

  return (
    <StepScreen
      step={{ current: TOTAL_STEPS, total: TOTAL_STEPS }}
      title="Check and finish"
      intro="This is what FORGE will use. Go back to change anything."
      primary={{ label: 'Finish', onPress: () => void finish(), busy, disabled: !profile }}
      onBack={() => router.back()}
    >
      {error ? (
        <Notice tone="warning" title="That could not be saved">
          {error}
        </Notice>
      ) : null}
      {!profile ? (
        <Notice tone="warning">Something is missing. Go back and complete the earlier steps.</Notice>
      ) : null}
      <Card>
        <AppText variant="label" tone="faint">
          You
        </AppText>
        <Row label="Height" value={height ? formatLength(height, draft.unitSystem) : NOT_SET} />
        <Row label="Weight today" value={weight ? formatMass(weight, draft.unitSystem) : NOT_SET} />
        <Row label="Energy equation" value={draft.sex ? LABELS.sex[draft.sex] : NOT_SET} />
      </Card>
      <Card>
        <AppText variant="label" tone="faint">
          Training
        </AppText>
        <Row label="Experience" value={draft.experience ? LABELS.experience[draft.experience] : NOT_SET} />
        <Row label="Training for" value={`${Math.floor(months / 12)} y ${months % 12} m`} />
        <Row label="Daily activity" value={draft.activity ? LABELS.activity[draft.activity] : NOT_SET} />
        <Row label="Days a week" value={draft.days ? String(draft.days) : NOT_SET} />
        <Row label="Session length" value={draft.minutes ? `${draft.minutes} min` : NOT_SET} />
      </Card>
      <Card>
        <AppText variant="label" tone="faint">
          Goal
        </AppText>
        <Row label="Main goal" value={draft.goal ? LABELS.goal[draft.goal] : NOT_SET} />
        <Row label="How you eat" value={draft.diet ? LABELS.diet[draft.diet] : NOT_SET} />
      </Card>
    </StepScreen>
  );
}

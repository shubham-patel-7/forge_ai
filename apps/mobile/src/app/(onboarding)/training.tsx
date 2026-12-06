import { router } from 'expo-router';
import { useState } from 'react';

import { Notice } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { TOTAL_STEPS, trainingAgeMonths, useDraft } from '@/onboarding/draft';
import { TrainingFields } from '@/onboarding/fields';

export default function Training() {
  const { draft } = useDraft();
  const [showErrors, setShowErrors] = useState(false);
  const valid = draft.experience !== null && draft.activity !== null && trainingAgeMonths(draft) !== null;

  return (
    <StepScreen
      step={{ current: 5, total: TOTAL_STEPS }}
      title="Your training"
      intro="This shapes how much work a plan asks of you and how fast it progresses."
      primary={{
        label: 'Continue',
        onPress: () => {
          setShowErrors(true);
          if (valid) router.push('/goal');
        },
      }}
      onBack={() => router.back()}
    >
      {showErrors && !valid ? (
        <Notice tone="warning">Choose your experience and daily activity to continue.</Notice>
      ) : null}
      <TrainingFields showErrors={showErrors} />
    </StepScreen>
  );
}

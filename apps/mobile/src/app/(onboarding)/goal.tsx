import { router } from 'expo-router';
import { useEffect, useState } from 'react';

import { forge } from '@/api/forge';
import { Notice } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { TOTAL_STEPS, useDraft } from '@/onboarding/draft';
import { GoalFields } from '@/onboarding/fields';

export default function Goal() {
  const { draft, update } = useDraft();
  const [blocked, setBlocked] = useState<string | null>(null);
  const [showErrors, setShowErrors] = useState(false);

  // The server decides what is safe to offer; this only stops the app offering it first.
  useEffect(() => {
    let active = true;
    void forge
      .screening()
      .then((results) => {
        if (!active) return;
        const restricted = results.some((result) => result.restrictions.includes('no_weight_loss_goal'));
        if (restricted) {
          setBlocked('Not available right now, based on your answers to the food and body-image questions.');
          if (draft.goal === 'fat_loss') update({ goal: null });
        }
      })
      .catch(() => {
        // If this cannot be loaded the server still refuses an unsafe goal on save.
      });
    return () => {
      active = false;
    };
    // Runs once when the step opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <StepScreen
      step={{ current: 6, total: TOTAL_STEPS }}
      title="What are you working towards?"
      intro="Pick the one that matters most right now. You can change it whenever you like."
      primary={{
        label: 'Continue',
        onPress: () => {
          setShowErrors(true);
          if (draft.goal) router.push('/measurements');
        },
      }}
      onBack={() => router.back()}
    >
      {showErrors && !draft.goal ? <Notice tone="warning">Choose a goal to continue.</Notice> : null}
      <GoalFields weightLossBlocked={blocked} />
    </StepScreen>
  );
}

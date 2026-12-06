import { router } from 'expo-router';

import { TOTAL_STEPS } from '@/onboarding/draft';
import { SPECIAL_SITUATIONS } from '@/onboarding/questions';
import { ScreeningStep } from '@/onboarding/ScreeningStep';

export default function SpecialSituations() {
  return (
    <ScreeningStep
      questionnaire={SPECIAL_SITUATIONS}
      step={{ current: 4, total: TOTAL_STEPS }}
      title="Anything we should know?"
      intro="In these situations calorie and protein targets should be agreed with your clinician, so FORGE will not set them for you automatically."
      onDone={() => router.push('/training')}
      onBack={() => router.back()}
    />
  );
}

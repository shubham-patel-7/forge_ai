import { router } from 'expo-router';

import { TOTAL_STEPS } from '@/onboarding/draft';
import { EATING_CHECK } from '@/onboarding/questions';
import { ScreeningStep } from '@/onboarding/ScreeningStep';

export default function EatingCheck() {
  return (
    <ScreeningStep
      questionnaire={EATING_CHECK}
      step={{ current: 3, total: TOTAL_STEPS }}
      title="Food and body image"
      intro="Calorie and weight tracking is not right for everyone. These five questions help FORGE decide which features to offer you. There are no wrong answers."
      onDone={() => router.push('/special-situations')}
      onBack={() => router.back()}
    />
  );
}

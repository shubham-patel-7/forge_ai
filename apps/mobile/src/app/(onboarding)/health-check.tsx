import { router } from 'expo-router';

import { TOTAL_STEPS } from '@/onboarding/draft';
import { HEALTH_CHECK } from '@/onboarding/questions';
import { ScreeningStep } from '@/onboarding/ScreeningStep';

export default function HealthCheck() {
  return (
    <ScreeningStep
      questionnaire={HEALTH_CHECK}
      step={{ current: 2, total: TOTAL_STEPS }}
      title="Health check"
      intro="Seven quick questions to check it is safe to start. A “yes” does not stop you using FORGE; it means checking with a doctor first."
      onDone={() => router.push('/eating-check')}
      onBack={() => router.back()}
    />
  );
}

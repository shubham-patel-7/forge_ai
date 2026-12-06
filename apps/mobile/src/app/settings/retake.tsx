import { router, useLocalSearchParams } from 'expo-router';

import { EATING_CHECK, HEALTH_CHECK, SPECIAL_SITUATIONS } from '@/onboarding/questions';
import { ScreeningStep } from '@/onboarding/ScreeningStep';

const BY_KIND = {
  parq: { questionnaire: HEALTH_CHECK, title: 'Health check' },
  scoff: { questionnaire: EATING_CHECK, title: 'Food and body image' },
  special_situation: { questionnaire: SPECIAL_SITUATIONS, title: 'Special situations' },
};

export default function Retake() {
  const { kind } = useLocalSearchParams<{ kind: keyof typeof BY_KIND }>();
  const check = BY_KIND[kind] ?? BY_KIND.parq;
  // Going back to the safety screen re-mounts it, so it shows the new result.
  const done = () => router.dismissTo('/settings/safety');
  return (
    <ScreeningStep
      questionnaire={check.questionnaire}
      title={check.title}
      intro="Answer for how things are now. The new result replaces the old one."
      onDone={done}
      onBack={() => router.back()}
    />
  );
}

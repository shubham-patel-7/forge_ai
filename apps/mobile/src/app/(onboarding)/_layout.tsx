import { Stack } from 'expo-router';

import { DraftProvider } from '@/onboarding/draft';
import { useTheme } from '@/theme';

export default function OnboardingLayout() {
  const { colors } = useTheme();
  return (
    <DraftProvider>
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }} />
    </DraftProvider>
  );
}

import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import type { ComponentProps } from 'react';
import { View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { useTheme } from '@/theme';

const POINTS: { icon: ComponentProps<typeof Ionicons>['name']; title: string; body: string }[] = [
  {
    icon: 'barbell',
    title: 'Training that fits you',
    body: 'Built around your experience, your equipment and the time you have.',
  },
  {
    icon: 'analytics',
    title: 'Honest numbers',
    body: 'Every estimate is labelled as an estimate. Nothing is invented.',
  },
  {
    icon: 'shield-checkmark',
    title: 'Safety first',
    body: 'A short health check before you start, and limits that cannot be switched off.',
  },
];

export default function Welcome() {
  const { colors, space, radius } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View
      style={{
        flex: 1,
        backgroundColor: colors.background,
        paddingTop: insets.top + space.xxxl,
        paddingBottom: Math.max(insets.bottom, space.lg),
        paddingHorizontal: space.xl,
        justifyContent: 'space-between',
      }}
    >
      <View style={{ gap: space.xl }}>
        <View style={{ gap: space.sm }}>
          <AppText variant="label" tone="accent">
            Fitness and nutrition coach
          </AppText>
          <AppText variant="display" accessibilityRole="header" style={{ fontSize: 48, lineHeight: 52 }}>
            FORGE
          </AppText>
          <AppText variant="heading" tone="muted">
            Train, eat and recover on a plan built from your own data.
          </AppText>
        </View>
        <View style={{ gap: space.lg }}>
          {POINTS.map((point) => (
            <View key={point.title} style={{ flexDirection: 'row', gap: space.lg, alignItems: 'center' }}>
              <View
                style={{
                  width: 48,
                  height: 48,
                  borderRadius: radius.md,
                  backgroundColor: colors.accentMuted,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <Ionicons name={point.icon} size={24} color={colors.accent} />
              </View>
              <View style={{ flex: 1 }}>
                <AppText variant="bodyStrong">{point.title}</AppText>
                <AppText variant="caption" tone="muted">
                  {point.body}
                </AppText>
              </View>
            </View>
          ))}
        </View>
      </View>
      <View style={{ gap: space.sm }}>
        <Button label="Create account" onPress={() => router.push('/register')} />
        <Button label="I already have an account" variant="secondary" onPress={() => router.push('/sign-in')} />
        <AppText variant="caption" tone="faint" style={{ textAlign: 'center', marginTop: space.sm }}>
          For adults aged 18 and over. General fitness guidance, not medical advice.
        </AppText>
      </View>
    </View>
  );
}

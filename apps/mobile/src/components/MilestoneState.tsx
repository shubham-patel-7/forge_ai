import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps } from 'react';
import { View } from 'react-native';

import { useTheme } from '@/theme';

import { AppText } from './AppText';
import { Card, Pill } from './Card';

interface Props {
  icon: ComponentProps<typeof Ionicons>['name'];
  milestone: string;
  summary: string;
  arriving: string[];
  principle: string;
}

/**
 * Honest empty state for an area that is not built yet. It says what is coming and
 * when, and shows no sample numbers: the app never displays data that is not real.
 */
export function MilestoneState({ icon, milestone, summary, arriving, principle }: Props) {
  const { colors, radius, space } = useTheme();
  return (
    <>
      <Card>
        <View
          style={{
            width: 56,
            height: 56,
            borderRadius: radius.md,
            backgroundColor: colors.accentMuted,
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Ionicons name={icon} size={28} color={colors.accent} />
        </View>
        <Pill label={`Arrives in ${milestone}`} tone="accent" />
        <AppText variant="heading">{summary}</AppText>
        <View style={{ gap: space.sm }}>
          {arriving.map((item) => (
            <View key={item} style={{ flexDirection: 'row', gap: space.md }}>
              <AppText tone="accent">•</AppText>
              <AppText tone="muted" style={{ flex: 1 }}>
                {item}
              </AppText>
            </View>
          ))}
        </View>
      </Card>
      <Card style={{ backgroundColor: 'transparent' }}>
        <AppText variant="label" tone="faint">
          How it will work
        </AppText>
        <AppText tone="muted">{principle}</AppText>
      </Card>
    </>
  );
}

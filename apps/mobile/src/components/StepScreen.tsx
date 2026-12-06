import type { ReactNode } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useTheme } from '@/theme';

import { AppText } from './AppText';
import { Button } from './Card';

interface Props {
  /** e.g. { current: 2, total: 8 }. Omit outside a numbered flow. */
  step?: { current: number; total: number };
  title: string;
  intro?: string;
  children: ReactNode;
  primary: { label: string; onPress: () => void; disabled?: boolean; busy?: boolean };
  secondary?: { label: string; onPress: () => void };
  onBack?: () => void;
}

/**
 * A form step: content scrolls, the main action stays pinned in the lower third where the
 * thumb is, and the keyboard never covers it.
 */
export function StepScreen({ step, title, intro, children, primary, secondary, onBack }: Props) {
  const { colors, space, radius } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <KeyboardAvoidingView
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      style={{ flex: 1, backgroundColor: colors.background }}
    >
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{
          paddingTop: insets.top + space.lg,
          paddingHorizontal: space.lg,
          paddingBottom: space.xl,
          gap: space.lg,
        }}
      >
        {step ? (
          <View
            accessible
            accessibilityRole="progressbar"
            accessibilityLabel={`Step ${step.current} of ${step.total}`}
            accessibilityValue={{ min: 0, max: step.total, now: step.current }}
            style={{ gap: space.sm }}
          >
            <View style={{ flexDirection: 'row', gap: space.xs }}>
              {Array.from({ length: step.total }, (_, index) => (
                <View
                  key={index}
                  style={{
                    flex: 1,
                    height: 4,
                    borderRadius: radius.pill,
                    backgroundColor: index < step.current ? colors.accent : colors.border,
                  }}
                />
              ))}
            </View>
            <AppText variant="label" tone="faint">
              Step {step.current} of {step.total}
            </AppText>
          </View>
        ) : null}
        <View style={{ gap: space.sm }}>
          <AppText variant="title" accessibilityRole="header">
            {title}
          </AppText>
          {intro ? <AppText tone="muted">{intro}</AppText> : null}
        </View>
        {children}
      </ScrollView>
      <View
        style={{
          paddingHorizontal: space.lg,
          paddingTop: space.md,
          paddingBottom: Math.max(insets.bottom, space.lg),
          gap: space.sm,
          borderTopWidth: 1,
          borderTopColor: colors.border,
          backgroundColor: colors.background,
        }}
      >
        <Button
          label={primary.busy ? 'Saving…' : primary.label}
          onPress={primary.onPress}
          disabled={primary.disabled || primary.busy}
        />
        {secondary || onBack ? (
          <View style={{ flexDirection: 'row', gap: space.sm }}>
            {onBack ? (
              <View style={{ flex: 1 }}>
                <Button label="Back" variant="secondary" onPress={onBack} />
              </View>
            ) : null}
            {secondary ? (
              <View style={{ flex: 1 }}>
                <Button label={secondary.label} variant="secondary" onPress={secondary.onPress} />
              </View>
            ) : null}
          </View>
        ) : null}
      </View>
    </KeyboardAvoidingView>
  );
}

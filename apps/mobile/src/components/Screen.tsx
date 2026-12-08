import Ionicons from '@expo/vector-icons/Ionicons';
import type { ComponentProps, ReactNode } from 'react';
import { Pressable, RefreshControl, ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useTheme } from '@/theme';

import { AppText } from './AppText';

interface Props {
  eyebrow?: string;
  title: string;
  children: ReactNode;
  refreshing?: boolean;
  onRefresh?: () => void;
  onBack?: () => void;
  action?: { icon: ComponentProps<typeof Ionicons>['name']; label: string; onPress: () => void };
}

/** Standard scrolling screen: safe-area aware, large left-aligned title. */
export function Screen({ eyebrow, title, children, refreshing, onRefresh, onBack, action }: Props) {
  const { colors, space, touchTarget } = useTheme();
  const insets = useSafeAreaInsets();
  const iconButton = (
    icon: ComponentProps<typeof Ionicons>['name'],
    label: string,
    onPress: () => void,
  ) => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={8}
      onPress={onPress}
      style={({ pressed }) => ({
        width: touchTarget,
        height: touchTarget,
        alignItems: 'center',
        justifyContent: 'center',
        opacity: pressed ? 0.6 : 1,
      })}
    >
      <Ionicons name={icon} size={26} color={colors.text} />
    </Pressable>
  );
  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: colors.background }}
      keyboardShouldPersistTaps="handled"
      automaticallyAdjustKeyboardInsets
      contentContainerStyle={{
        paddingTop: insets.top + (onBack ? space.xs : space.lg),
        paddingBottom: space.xxxl,
        paddingHorizontal: space.lg,
        gap: space.lg,
      }}
      refreshControl={
        onRefresh ? (
          <RefreshControl
            refreshing={refreshing ?? false}
            onRefresh={onRefresh}
            tintColor={colors.textMuted}
          />
        ) : undefined
      }
    >
      {onBack ? <View style={{ marginLeft: -space.md }}>{iconButton('chevron-back', 'Back', onBack)}</View> : null}
      <View style={{ flexDirection: 'row', alignItems: 'flex-end', marginBottom: space.sm }}>
        <View style={{ flex: 1, gap: space.xs }}>
          {eyebrow ? (
            <AppText variant="label" tone="accent">
              {eyebrow}
            </AppText>
          ) : null}
          <AppText variant="display" accessibilityRole="header">
            {title}
          </AppText>
        </View>
        {action ? iconButton(action.icon, action.label, action.onPress) : null}
      </View>
      {children}
    </ScrollView>
  );
}

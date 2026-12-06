import { Text, type TextProps, type TextStyle } from 'react-native';

import { useTheme } from '@/theme';
import type { Palette, TypeVariant } from '@/theme/tokens';

type Tone = 'default' | 'muted' | 'faint' | 'accent' | 'success' | 'warning' | 'danger' | 'estimate';

const toneColor: Record<Tone, keyof Palette> = {
  default: 'text',
  muted: 'textMuted',
  faint: 'textFaint',
  accent: 'accent',
  success: 'success',
  warning: 'warning',
  danger: 'danger',
  estimate: 'estimate',
};

interface Props extends TextProps {
  variant?: TypeVariant;
  tone?: Tone;
}

/** The only text component screens use. Scales with Dynamic Type, capped so layouts hold. */
export function AppText({ variant = 'body', tone = 'default', style, ...rest }: Props) {
  const { colors, type } = useTheme();
  const base = type[variant] as TextStyle;
  const extra: TextStyle =
    variant === 'numeral'
      ? { fontVariant: ['tabular-nums'] }
      : variant === 'label'
        ? { textTransform: 'uppercase' }
        : {};
  return (
    <Text
      maxFontSizeMultiplier={variant === 'display' || variant === 'numeral' ? 1.3 : 1.8}
      {...rest}
      style={[base, extra, { color: colors[toneColor[tone]] }, style]}
    />
  );
}

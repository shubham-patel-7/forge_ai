/**
 * FORGE design tokens. Screens never hard-code a colour, size or spacing value;
 * they read from here through `useTheme()`.
 *
 * Direction: dark-first, high contrast, one accent. The app is read at arm's length,
 * mid-set, with sweaty hands, so numbers are large and targets are generous.
 */

export type ColorScheme = 'dark' | 'light';

export interface Palette {
  background: string;
  surface: string;
  surfaceRaised: string;
  border: string;
  text: string;
  textMuted: string;
  textFaint: string;
  accent: string;
  accentMuted: string;
  onAccent: string;
  success: string;
  warning: string;
  danger: string;
  /** Used for anything calculated or estimated, so it never reads as a measurement. */
  estimate: string;
}

const dark: Palette = {
  background: '#0A0B0D',
  surface: '#14161A',
  surfaceRaised: '#1C1F24',
  border: '#2A2E35',
  text: '#F5F6F7',
  textMuted: '#A3A9B2',
  textFaint: '#6B727C',
  accent: '#FF6B1A',
  accentMuted: '#3A1E0E',
  onAccent: '#140A03',
  success: '#3DDC97',
  warning: '#FFC857',
  danger: '#FF5A5F',
  estimate: '#8AB4FF',
};

const light: Palette = {
  background: '#F5F4F1',
  surface: '#FFFFFF',
  surfaceRaised: '#FFFFFF',
  border: '#E1DED8',
  text: '#101214',
  textMuted: '#555B64',
  textFaint: '#8A9099',
  accent: '#D9480F',
  accentMuted: '#FCE7DC',
  onAccent: '#FFFFFF',
  success: '#0F8A5F',
  warning: '#A66A00',
  danger: '#C92A2A',
  estimate: '#1C5FD4',
};

export const palettes: Record<ColorScheme, Palette> = { dark, light };

/** 4-point spacing scale. */
export const space = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
  xxxl: 48,
} as const;

export const radius = {
  sm: 8,
  md: 14,
  lg: 20,
  pill: 999,
} as const;

/** Minimum touch target. Larger than Apple's 44pt on purpose: gym use. */
export const touchTarget = 48;

export const type = {
  display: { fontSize: 34, lineHeight: 40, fontWeight: '800', letterSpacing: -0.5 },
  title: { fontSize: 24, lineHeight: 30, fontWeight: '700', letterSpacing: -0.3 },
  heading: { fontSize: 18, lineHeight: 24, fontWeight: '600' },
  body: { fontSize: 16, lineHeight: 24, fontWeight: '400' },
  bodyStrong: { fontSize: 16, lineHeight: 24, fontWeight: '600' },
  caption: { fontSize: 13, lineHeight: 18, fontWeight: '400' },
  label: { fontSize: 12, lineHeight: 16, fontWeight: '700', letterSpacing: 1.2 },
  /** Loads, reps, calories. Tabular so digits do not jump as they change. */
  numeral: { fontSize: 40, lineHeight: 44, fontWeight: '700', letterSpacing: -1 },
} as const;

export type TypeVariant = keyof typeof type;

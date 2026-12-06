import { useColorScheme } from 'react-native';

import { palettes, radius, space, touchTarget, type, type ColorScheme, type Palette } from './tokens';

export interface Theme {
  scheme: ColorScheme;
  colors: Palette;
  space: typeof space;
  radius: typeof radius;
  type: typeof type;
  touchTarget: number;
}

/** Follows the system appearance. Dark is the default when the system does not say. */
export function useTheme(): Theme {
  const scheme: ColorScheme = useColorScheme() === 'light' ? 'light' : 'dark';
  return { scheme, colors: palettes[scheme], space, radius, type, touchTarget };
}

export { palettes, radius, space, touchTarget, type };
export type { ColorScheme, Palette };

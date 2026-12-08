import { palettes, type Palette } from '@/theme/tokens';

/** WCAG 2.x contrast ratio between two #RRGGBB colours. */
function contrast(a: string, b: string): number {
  const channel = (hex: string, i: number) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const luminance = (hex: string) =>
    0.2126 * channel(hex, 1) + 0.7152 * channel(hex, 3) + 0.0722 * channel(hex, 5);
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

const textTones: (keyof Palette)[] = [
  'text', 'textMuted', 'textFaint', 'accent', 'success', 'warning', 'danger', 'estimate',
];
const surfaces: (keyof Palette)[] = ['background', 'surface', 'surfaceRaised', 'accentMuted'];

describe.each(Object.entries(palettes))('%s theme meets WCAG AA (4.5:1, NFR-5)', (_, colors) => {
  it.each(textTones.flatMap((tone) => surfaces.map((bg) => [tone, bg])))('%s on %s', (tone, bg) => {
    expect(contrast(colors[tone], colors[bg])).toBeGreaterThanOrEqual(4.5);
  });

  it('button text on the accent', () => {
    expect(contrast(colors.onAccent, colors.accent)).toBeGreaterThanOrEqual(4.5);
  });
});

it('the contrast maths matches known values', () => {
  expect(contrast('#000000', '#FFFFFF')).toBeCloseTo(21, 5);
  expect(contrast('#777777', '#FFFFFF')).toBeCloseTo(4.48, 2);
});

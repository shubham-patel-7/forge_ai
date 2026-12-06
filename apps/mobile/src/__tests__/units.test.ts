import {
  cmToFtIn,
  cmToIn,
  formatLength,
  formatMass,
  ftInToCm,
  inToCm,
  kgToLb,
  lbToKg,
  parseNumber,
} from '@/lib/units';

describe('unit conversion', () => {
  it('uses the exact definitions', () => {
    expect(lbToKg(1)).toBeCloseTo(0.45359237, 8);
    expect(inToCm(1)).toBe(2.54);
    expect(kgToLb(80)).toBeCloseTo(176.37, 2);
    expect(ftInToCm(5, 9)).toBeCloseTo(175.26, 2);
  });

  it('round-trips without drift', () => {
    for (const kg of [40, 62.5, 80, 123.4, 250]) expect(lbToKg(kgToLb(kg))).toBeCloseTo(kg, 9);
    for (const cm of [120, 165, 175.5, 210]) expect(inToCm(cmToIn(cm))).toBeCloseTo(cm, 9);
  });

  it('matches the science spec conversion: 0.8-1.0 g/lb is 1.76-2.20 g/kg', () => {
    expect(0.8 / lbToKg(1)).toBeCloseTo(1.76, 2);
    expect(1.0 / lbToKg(1)).toBeCloseTo(2.2, 2);
  });

  it('never shows 12 inches', () => {
    expect(cmToFtIn(182.8)).toEqual({ feet: 6, inches: 0 });
    expect(cmToFtIn(175)).toEqual({ feet: 5, inches: 8.9 });
    for (let cm = 120; cm <= 220; cm += 0.1) expect(cmToFtIn(cm).inches).toBeLessThan(12);
  });

  it('formats for display', () => {
    expect(formatMass(80, 'metric')).toBe('80.0 kg');
    expect(formatMass(80, 'imperial')).toBe('176.4 lb');
    expect(formatLength(175, 'metric')).toBe('175 cm');
    expect(formatLength(175, 'imperial')).toBe('5 ft 8.9 in');
  });

  it('parses typed numbers strictly', () => {
    expect(parseNumber('80')).toBe(80);
    expect(parseNumber(' 80,5 ')).toBe(80.5);
    for (const junk of ['', ' ', 'abc', '8o', '-5', '1.2.3', '1e3']) expect(parseNumber(junk)).toBeNull();
  });
});

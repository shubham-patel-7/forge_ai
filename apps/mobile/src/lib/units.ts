/**
 * Unit conversion at the edge (rule 9). The API and the database are metric only;
 * these functions exist so a person can type and read pounds, feet and inches.
 */

export type UnitSystem = 'metric' | 'imperial';

export const KG_PER_LB = 0.45359237;
export const CM_PER_INCH = 2.54;

export const lbToKg = (lb: number): number => lb * KG_PER_LB;
export const kgToLb = (kg: number): number => kg / KG_PER_LB;
export const inToCm = (inches: number): number => inches * CM_PER_INCH;
export const cmToIn = (cm: number): number => cm / CM_PER_INCH;

export function ftInToCm(feet: number, inches: number): number {
  return inToCm(feet * 12 + inches);
}

/** Whole feet plus inches rounded to one decimal, never showing "5 ft 12 in". */
export function cmToFtIn(cm: number): { feet: number; inches: number } {
  const totalInches = Math.round(cmToIn(cm) * 10) / 10;
  const feet = Math.floor(totalInches / 12);
  const inches = Math.round((totalInches - feet * 12) * 10) / 10;
  return { feet, inches };
}

export const round = (value: number, digits = 1): number => {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
};

/** Parses what a person typed. Accepts a comma as the decimal mark. Empty or junk is null. */
export function parseNumber(text: string): number | null {
  const cleaned = text.trim().replace(',', '.');
  if (cleaned === '' || !/^\d+(\.\d+)?$/.test(cleaned)) return null;
  return Number(cleaned);
}

export function formatMass(kg: number, system: UnitSystem): string {
  return system === 'imperial' ? `${round(kgToLb(kg)).toFixed(1)} lb` : `${round(kg).toFixed(1)} kg`;
}

export function formatLength(cm: number, system: UnitSystem): string {
  if (system === 'metric') return `${round(cm)} cm`;
  const { feet, inches } = cmToFtIn(cm);
  return `${feet} ft ${inches} in`;
}

export function formatGirth(cm: number, system: UnitSystem): string {
  return system === 'imperial' ? `${round(cmToIn(cm)).toFixed(1)} in` : `${round(cm).toFixed(1)} cm`;
}

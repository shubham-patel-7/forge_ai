import type { Schemas } from '@forge/api-client';

/** Display and entry rules for food logging. No nutrient maths: the server computes totals. */

type MealSlot = Schemas['FoodLogInput']['meal_slot'];
type MacroTargets = Schemas['MacroTargets'];
type Serving = Schemas['Serving'];

export const SLOTS: { value: MealSlot; label: string }[] = [
  { value: 'breakfast', label: 'Breakfast' },
  { value: 'lunch', label: 'Lunch' },
  { value: 'dinner', label: 'Dinner' },
  { value: 'snack', label: 'Snack' },
  { value: 'pre_workout', label: 'Pre-workout' },
  { value: 'post_workout', label: 'Post-workout' },
];

export const slotLabel = (slot: string) => SLOTS.find((s) => s.value === slot)?.label ?? slot;

/** A sensible slot for the time of day, so the common case needs no tap. */
export function slotForHour(hour: number): MealSlot {
  if (hour < 11) return 'breakfast';
  if (hour < 16) return 'lunch';
  if (hour < 18) return 'snack';
  return 'dinner';
}

const whole = (n: number) => Math.round(n).toLocaleString('en-US');

export function macroLine(m: MacroTargets): string {
  return `${whole(m.calories_kcal)} kcal · P ${whole(m.protein_g)} g · C ${whole(m.carbs_g)} g · F ${whole(m.fat_g)} g`;
}

/** Share of a target eaten, for a progress bar. Capped so an overshoot still draws. */
export function share(eaten: number, target: number): number {
  if (target <= 0) return 0;
  return Math.min(1.5, Math.max(0, eaten / target));
}

/** Grams for an amount: either a count of a household serving, or grams typed in. */
export function gramsFor(serving: Pick<Serving, 'grams'> | null, count: number | null, typedGrams: number | null): number | null {
  if (serving) return count && count > 0 ? Math.round(serving.grams * count * 10) / 10 : null;
  return typedGrams && typedGrams > 0 && typedGrams <= 5000 ? typedGrams : null;
}

/** Barcodes are 8 to 14 digits (EAN-8, UPC, EAN-13, ITF-14). Spaces from typing are ignored. */
export function cleanBarcode(text: string): string | null {
  const digits = text.replace(/\s+/g, '');
  return /^[0-9]{8,14}$/.test(digits) ? digits : null;
}

export function groupBySlot<T extends { meal_slot: string }>(entries: T[]): { slot: string; entries: T[] }[] {
  return SLOTS.map((s) => ({ slot: s.value as string, entries: entries.filter((e) => e.meal_slot === s.value) })).filter(
    (g) => g.entries.length > 0,
  );
}

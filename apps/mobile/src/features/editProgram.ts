import type { Schemas } from '@forge/api-client';

import type { ExerciseSummary, Program, Slot } from '@/api/forge';

/** A slot of the day being edited: an existing one, possibly re-pointed, or a new one. */
export type DraftSlot = Pick<Slot, 'intent' | 'category' | 'allowed_patterns' | 'logging_modality' | 'prescription'> & {
  key: string;
  exercise: ExerciseSummary | null;
};

export const draftSlot = (slot: Slot): DraftSlot => ({ ...slot, key: slot.id, exercise: slot.resolved_exercise ?? null });

/** Swapping the exercise keeps the prescription but follows the new exercise's logging type. */
export function withExercise(slot: DraftSlot, exercise: ExerciseSummary): DraftSlot {
  return { ...slot, exercise, logging_modality: exercise.logging_modality };
}

export function newSlot(exercise: ExerciseSummary, key: string): DraftSlot {
  const timed = exercise.logging_modality === 'timed';
  return {
    key,
    exercise,
    intent: 'Added by you',
    category: 'accessory',
    allowed_patterns: [exercise.primary_pattern],
    logging_modality: exercise.logging_modality,
    // A conservative accessory default; the server enforces the safety rules on save.
    prescription: timed ? { sets: 2, duration_s: 30, rest_s: 90 } : { sets: 2, rep_min: 8, rep_max: 12, rir_target: 3, rest_s: 90 },
  };
}

export function move<T>(list: T[], index: number, by: -1 | 1): T[] {
  const target = index + by;
  if (target < 0 || target >= list.length) return list;
  const next = [...list];
  [next[index], next[target]] = [next[target] as T, next[index] as T];
  return next;
}

/** The whole programme as a new version, with one day of one week replaced. */
export function toWrite(program: Program, weekNumber: number, dayIndex: number, slots: DraftSlot[]): Schemas['ProgramWrite'] {
  return {
    name: program.name,
    category: program.category,
    weeks: program.current_version.weeks.map((week) => ({
      week_number: week.week_number,
      phase_name: week.phase_name,
      volume_multiplier: week.volume_multiplier,
      is_planned_deload: week.is_planned_deload,
      intensity_band: week.intensity_band,
      focus: week.focus,
      notes: week.notes,
      days: week.days.map((day) => {
        const edited = week.week_number === weekNumber && day.day_index === dayIndex;
        return {
          day_index: day.day_index,
          title: day.title,
          intensity_tag: day.intensity_tag,
          optional: day.optional,
          slots: (edited ? slots : day.slots.map(draftSlot)).map((slot) => ({
            intent: slot.intent,
            category: slot.category,
            allowed_patterns: slot.allowed_patterns,
            logging_modality: slot.logging_modality,
            // Unused fields come back as null; the server wants them absent.
            prescription: Object.fromEntries(Object.entries(slot.prescription).filter(([, v]) => v != null)),
            exercise_id: slot.exercise?.id ?? null,
          })),
        };
      }),
    })),
  };
}

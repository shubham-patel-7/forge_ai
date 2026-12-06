import { createContext, useContext, useMemo, useState, type ReactNode } from 'react';

import type { Profile } from '@/api/forge';
import { cmToFtIn, ftInToCm, parseNumber, round, type UnitSystem } from '@/lib/units';

export const TOTAL_STEPS = 8;

/** What the person has typed so far. Text stays text until a step validates it. */
export interface Draft {
  unitSystem: UnitSystem;
  sex: Profile['sex_for_equations'] | null;
  heightCm: string;
  heightFt: string;
  heightIn: string;
  weight: string;
  experience: Profile['experience_level'] | null;
  trainingYears: string;
  trainingMonths: string;
  activity: Profile['activity_level'] | null;
  days: number | null;
  minutes: number | null;
  goal: Profile['primary_goal'] | null;
  diet: NonNullable<Profile['diet_type']> | null;
  region: 'IN' | 'ASIA' | 'OTHER' | null;
}

export const EMPTY_DRAFT: Draft = {
  unitSystem: 'metric',
  sex: null,
  heightCm: '',
  heightFt: '',
  heightIn: '',
  weight: '',
  experience: null,
  trainingYears: '',
  trainingMonths: '',
  activity: null,
  days: null,
  minutes: null,
  goal: null,
  diet: null,
  region: null,
};

export function draftFromProfile(profile: Profile, unitSystem: UnitSystem): Draft {
  const { feet, inches } = cmToFtIn(profile.height_cm);
  return {
    ...EMPTY_DRAFT,
    unitSystem,
    sex: profile.sex_for_equations,
    heightCm: String(round(profile.height_cm)),
    heightFt: String(feet),
    heightIn: String(inches),
    experience: profile.experience_level,
    trainingYears: String(Math.floor(profile.training_age_months / 12)),
    trainingMonths: String(profile.training_age_months % 12),
    activity: profile.activity_level,
    days: profile.training_days_per_week ?? null,
    minutes: profile.session_duration_min ?? null,
    goal: profile.primary_goal,
    diet: profile.diet_type ?? null,
    region: (profile.region as Draft['region']) ?? null,
  };
}

// The same limits the API enforces, so the person hears about a typo before submitting.
const HEIGHT_CM = { min: 100, max: 250 };
const WEIGHT_KG = { min: 25, max: 400 };

export function heightCm(draft: Draft): number | null {
  const cm =
    draft.unitSystem === 'metric'
      ? parseNumber(draft.heightCm)
      : (() => {
          const feet = parseNumber(draft.heightFt);
          const inches = draft.heightIn.trim() === '' ? 0 : parseNumber(draft.heightIn);
          return feet === null || inches === null || inches >= 12 ? null : ftInToCm(feet, inches);
        })();
  return cm !== null && cm >= HEIGHT_CM.min && cm <= HEIGHT_CM.max ? round(cm) : null;
}

export function weightKg(draft: Draft): number | null {
  const typed = parseNumber(draft.weight);
  if (typed === null) return null;
  const kg = draft.unitSystem === 'metric' ? typed : typed * 0.45359237;
  return kg > WEIGHT_KG.min && kg < WEIGHT_KG.max ? round(kg, 2) : null;
}

export function trainingAgeMonths(draft: Draft): number | null {
  const years = draft.trainingYears.trim() === '' ? 0 : parseNumber(draft.trainingYears);
  const months = draft.trainingMonths.trim() === '' ? 0 : parseNumber(draft.trainingMonths);
  if (years === null || months === null || !Number.isInteger(years) || !Number.isInteger(months)) return null;
  return months < 12 && years <= 80 ? years * 12 + months : null;
}

/** The API body, or null while a required answer is missing or invalid. */
export function toProfile(draft: Draft, dateOfBirth: string, timezone: string): Profile | null {
  const height = heightCm(draft);
  const trainingAge = trainingAgeMonths(draft);
  if (!draft.sex || height === null || !draft.experience || trainingAge === null) return null;
  if (!draft.activity || !draft.goal) return null;
  return {
    date_of_birth: dateOfBirth,
    sex_for_equations: draft.sex,
    height_cm: height,
    experience_level: draft.experience,
    training_age_months: trainingAge,
    activity_level: draft.activity,
    primary_goal: draft.goal,
    diet_type: draft.diet,
    training_days_per_week: draft.days,
    session_duration_min: draft.minutes,
    region: draft.region,
    timezone,
  };
}

interface DraftValue {
  draft: Draft;
  update: (patch: Partial<Draft>) => void;
}

const DraftContext = createContext<DraftValue | null>(null);

export function DraftProvider({ initial, children }: { initial?: Draft; children: ReactNode }) {
  const [draft, setDraft] = useState<Draft>(initial ?? EMPTY_DRAFT);
  const value = useMemo(
    () => ({ draft, update: (patch: Partial<Draft>) => setDraft((prev) => ({ ...prev, ...patch })) }),
    [draft],
  );
  return <DraftContext.Provider value={value}>{children}</DraftContext.Provider>;
}

export function useDraft(): DraftValue {
  const value = useContext(DraftContext);
  if (!value) throw new Error('useDraft must be used inside DraftProvider');
  return value;
}

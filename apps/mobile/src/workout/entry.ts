import { kgToLb, lbToKg, parseNumber, round, type UnitSystem } from '@/lib/units';

import type { LocalExercise, SetLog } from './model';

/**
 * What to ask for on each kind of set, and how typed text becomes a set. The checks mirror the
 * server's (science spec §2.3, §4.2) so the person is told at once, offline, instead of later.
 */

type Modality = LocalExercise['modality'];
export type Key =
  | 'load' | 'reps' | 'assist' | 'seconds' | 'minutes' | 'distance' | 'time' | 'effort'
  | 'contacts' | 'implement' | 'throwDistance' | 'zone' | 'heartRate' | 'rpe';
export type Draft = Partial<Record<Key, string>>;

export interface FieldSpec {
  key: Key;
  label: string;
  unit?: string;
  optional?: boolean;
}

export interface Context {
  system: UnitSystem;
  quality: boolean;
  setType: SetLog['set_type'];
  /** Lowest reps-in-reserve allowed; above 0 for heavy barbell lifts. */
  rirFloor: number;
}

const mass = (system: UnitSystem) => (system === 'imperial' ? 'lb' : 'kg');

export function fieldsFor(modality: Modality, ctx: Pick<Context, 'system'>): FieldSpec[] {
  const w = mass(ctx.system);
  switch (modality) {
    case 'load_reps': return [{ key: 'load', label: 'Weight', unit: w }, { key: 'reps', label: 'Reps' }];
    case 'bodyweight_reps': return [{ key: 'reps', label: 'Reps' }];
    case 'assisted_reps': return [{ key: 'assist', label: 'Assistance', unit: w }, { key: 'reps', label: 'Reps' }];
    case 'timed': return [{ key: 'seconds', label: 'Time', unit: 's' }];
    case 'distance_time':
      return [
        { key: 'distance', label: 'Distance', unit: 'm', optional: true },
        { key: 'time', label: 'Time', unit: 's', optional: true },
        { key: 'effort', label: 'Effort', unit: '%', optional: true },
      ];
    case 'jump': return [{ key: 'contacts', label: 'Ground contacts' }];
    case 'throw':
      return [
        { key: 'reps', label: 'Throws' },
        { key: 'implement', label: 'Ball weight', unit: w, optional: true },
        { key: 'throwDistance', label: 'Distance', unit: 'm', optional: true },
      ];
    case 'cardio_zone':
      return [
        { key: 'minutes', label: 'Time', unit: 'min' },
        { key: 'zone', label: 'Zone', optional: true },
        { key: 'heartRate', label: 'Average heart rate', unit: 'bpm', optional: true },
      ];
    case 'mobility': return [{ key: 'minutes', label: 'Time', unit: 'min' }];
    case 'free_activity':
      return [{ key: 'minutes', label: 'Time', unit: 'min' }, { key: 'rpe', label: 'How hard overall (1–10)' }];
  }
}

/** Reps in reserve is asked only where it means something: strength-style working sets. */
export function asksRir(modality: Modality, ctx: Pick<Context, 'quality' | 'setType'>): boolean {
  return (
    ['load_reps', 'bodyweight_reps', 'assisted_reps'].includes(modality) &&
    !ctx.quality &&
    ctx.setType !== 'warmup'
  );
}

/** The lowest and highest reps-in-reserve to offer. Failure is a separate choice, never offered on heavy barbell lifts or quality work. */
export const rirChoices = (floor: number): number[] => [0, 1, 2, 3, 4].filter((n) => n >= floor);

export const allowsFailure = (ctx: Pick<Context, 'quality' | 'rirFloor'>) => !ctx.quality && ctx.rirFloor === 0;

export interface Built {
  patch?: Pick<SetLog, 'reps' | 'load_kg' | 'duration_s' | 'distance_m' | 'metrics'>;
  error?: string;
}

const NONE = { reps: null, load_kg: null, duration_s: null, distance_m: null, metrics: null } as const;

export function buildPatch(modality: Modality, draft: Draft, ctx: Pick<Context, 'system'>): Built {
  const num = (key: Key): number | null => parseNumber(draft[key] ?? '');
  const given = (key: Key) => (draft[key] ?? '').trim() !== '';
  const bad = (spec: FieldSpec) => given(spec.key) && num(spec.key) === null;
  for (const spec of fieldsFor(modality, ctx)) {
    if (bad(spec)) return { error: `${spec.label} must be a number.` };
    if (!spec.optional && !given(spec.key)) return { error: `Enter ${spec.label.toLowerCase()}.` };
  }
  const kg = (key: Key) => {
    const n = num(key);
    return n === null ? null : round(ctx.system === 'imperial' ? lbToKg(n) : n, 2);
  };
  const whole = (key: Key) => {
    const n = num(key);
    return n === null ? null : Math.round(n);
  };
  const reps = whole('reps');
  switch (modality) {
    case 'load_reps': return { patch: { ...NONE, reps, load_kg: kg('load') } };
    case 'bodyweight_reps': return { patch: { ...NONE, reps } };
    case 'assisted_reps':
      return { patch: { ...NONE, reps, metrics: { modality: 'assisted_reps', assist_kg: kg('assist') ?? 0 } } };
    case 'timed': return { patch: { ...NONE, duration_s: whole('seconds') } };
    case 'distance_time': {
      if (!given('distance') && !given('time')) return { error: 'Enter the distance or the time.' };
      return {
        patch: {
          ...NONE,
          distance_m: num('distance'),
          metrics: { modality: 'distance_time', time_s: num('time'), effort_pct: whole('effort') },
        },
      };
    }
    case 'jump': return { patch: { ...NONE, metrics: { modality: 'jump', contacts: whole('contacts') ?? 0 } } };
    case 'throw':
      return {
        patch: {
          ...NONE,
          reps,
          metrics: { modality: 'throw', implement_kg: kg('implement'), throw_distance_m: num('throwDistance') },
        },
      };
    case 'cardio_zone':
      return {
        patch: {
          ...NONE,
          duration_s: Math.round((num('minutes') ?? 0) * 60),
          metrics: { modality: 'cardio_zone', zone: whole('zone'), avg_hr: whole('heartRate') },
        },
      };
    case 'mobility': return { patch: { ...NONE, duration_s: Math.round((num('minutes') ?? 0) * 60) } };
    case 'free_activity': {
      const rpe = whole('rpe');
      if (rpe === null || rpe < 1 || rpe > 10) return { error: 'How hard overall must be between 1 and 10.' };
      return {
        patch: {
          ...NONE,
          duration_s: Math.round((num('minutes') ?? 0) * 60),
          metrics: { modality: 'free_activity', session_rpe: rpe },
        },
      };
    }
  }
}

/** Turns a saved set back into text, so editing and "same as last time" start from real values. */
export function draftFrom(set: Pick<SetLog, 'reps' | 'load_kg' | 'duration_s' | 'distance_m' | 'metrics'>, system: UnitSystem): Draft {
  const text = (n: number | null | undefined, f: (x: number) => number = (x) => x) =>
    n == null ? undefined : String(round(f(n), 2));
  const heavy = (kg: number | null | undefined) => text(kg, (x) => (system === 'imperial' ? kgToLb(x) : x));
  const m = set.metrics;
  return {
    load: heavy(set.load_kg),
    reps: text(set.reps),
    seconds: text(set.duration_s),
    minutes: text(set.duration_s, (x) => x / 60),
    distance: text(set.distance_m),
    ...(m?.modality === 'assisted_reps' ? { assist: heavy(m.assist_kg) } : {}),
    ...(m?.modality === 'distance_time' ? { time: text(m.time_s), effort: text(m.effort_pct) } : {}),
    ...(m?.modality === 'jump' ? { contacts: text(m.contacts) } : {}),
    ...(m?.modality === 'throw' ? { implement: heavy(m.implement_kg), throwDistance: text(m.throw_distance_m) } : {}),
    ...(m?.modality === 'cardio_zone' ? { zone: text(m.zone), heartRate: text(m.avg_hr) } : {}),
    ...(m?.modality === 'free_activity' ? { rpe: text(m.session_rpe) } : {}),
  };
}

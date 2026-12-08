import { formatMass, round, type UnitSystem } from '@/lib/units';

import type { LocalExercise, SetLog } from './model';

type Modality = LocalExercise['modality'];

export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n: number) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}

/** "1 h 05 min" for summaries. */
export function formatSpan(totalSeconds: number): string {
  const minutes = Math.round(totalSeconds / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')} min` : `${minutes} min`;
}

const mins = (s: number) => (s >= 120 ? `${round(s / 60)} min` : `${s} s`);

/** One line describing a logged set, in the person's units. */
export function describeSet(set: SetLog, modality: Modality, system: UnitSystem): string {
  if (set.status === 'skipped') return 'Skipped';
  const m = set.metrics;
  const parts: string[] = [];
  switch (modality) {
    case 'load_reps':
      parts.push(set.load_kg != null ? `${formatMass(set.load_kg, system)} × ${set.reps ?? '?'}` : `${set.reps ?? '?'} reps`);
      break;
    case 'bodyweight_reps': parts.push(`${set.reps ?? '?'} reps`); break;
    case 'assisted_reps':
      parts.push(`${set.reps ?? '?'} reps`);
      if (m?.modality === 'assisted_reps') parts.push(`${formatMass(m.assist_kg, system)} assistance`);
      break;
    case 'timed': parts.push(mins(set.duration_s ?? 0)); break;
    case 'distance_time':
      if (set.distance_m != null) parts.push(`${set.distance_m} m`);
      if (m?.modality === 'distance_time') {
        if (m.time_s != null) parts.push(`${m.time_s} s`);
        if (m.effort_pct != null) parts.push(`${m.effort_pct}% effort`);
      }
      break;
    case 'jump': parts.push(m?.modality === 'jump' ? `${m.contacts} contacts` : 'Jumps'); break;
    case 'throw':
      parts.push(`${set.reps ?? '?'} throws`);
      if (m?.modality === 'throw' && m.implement_kg != null) parts.push(formatMass(m.implement_kg, system));
      break;
    case 'cardio_zone':
      parts.push(mins(set.duration_s ?? 0));
      if (m?.modality === 'cardio_zone' && m.zone != null) parts.push(`zone ${m.zone}`);
      break;
    case 'mobility': parts.push(mins(set.duration_s ?? 0)); break;
    case 'free_activity':
      parts.push(mins(set.duration_s ?? 0));
      if (m?.modality === 'free_activity') parts.push(`effort ${m.session_rpe}/10`);
      break;
  }
  if (set.rir != null) parts.push(`${set.rir} in reserve`);
  if (set.set_type === 'failure') parts.push('to failure');
  return parts.join(' · ');
}

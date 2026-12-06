import { View } from 'react-native';

import type { ExerciseSummary, ProgramDay, Slot } from '@/api/forge';
import { AppText } from '@/components/AppText';
import { Pill } from '@/components/Card';
import { useTheme } from '@/theme';

export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

/** "squat_rack" -> "Squat rack". Slugs are never shown raw. */
export const words = (slug: string) => {
  const text = slug.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export function describePrescription(p: Slot['prescription']): string {
  const parts: string[] = [];
  const reps =
    p.rep_min && p.rep_max ? (p.rep_min === p.rep_max ? `${p.rep_min}` : `${p.rep_min}-${p.rep_max}`) : null;
  if (p.sets && reps) parts.push(`${p.sets} × ${reps}`);
  else if (p.sets) parts.push(`${p.sets} sets`);
  if (p.distance_m) parts.push(`${p.distance_m} m`);
  if (p.duration_s) {
    parts.push(p.duration_s >= 120 ? `${Math.round(p.duration_s / 60)} min` : `${p.duration_s} s`);
  }
  if (p.effort_pct) parts.push(`${p.effort_pct}% effort`);
  if (p.zone) parts.push(`zone ${p.zone}`);
  if (p.rir_target != null) parts.push(`stop with ${p.rir_target} reps left`);
  if (p.rest_s) parts.push(`rest ${p.rest_s} s`);
  return parts.join(' · ');
}

export function DraftTag({ exercise }: { exercise: ExerciseSummary }) {
  if (exercise.review_status === 'draft') return <Pill label="Draft, not expert reviewed" tone="estimate" />;
  if (exercise.review_status === 'custom') return <Pill label="Your own" />;
  return null;
}

/** One planned day: what to do, how much, and why anything was swapped. */
export function DaySlots({ day }: { day: ProgramDay }) {
  const { space } = useTheme();
  if (day.slots.length === 0) {
    return <AppText tone="muted">Rest. Nothing to do.</AppText>;
  }
  return (
    <View style={{ gap: space.lg }}>
      {day.slots.map((slot) => (
        <View key={slot.id} style={{ gap: space.xs }}>
          <AppText variant="caption" tone="faint">
            {slot.intent}
          </AppText>
          <AppText variant="bodyStrong">{slot.resolved_exercise?.name ?? 'No suitable exercise'}</AppText>
          <AppText tone="muted">{describePrescription(slot.prescription)}</AppText>
          {slot.prescription.notes ? (
            <AppText variant="caption" tone="warning">
              {slot.prescription.notes}
            </AppText>
          ) : null}
          {slot.resolution_reason ? (
            <AppText variant="caption" tone="faint">
              {slot.resolution_reason}
            </AppText>
          ) : null}
        </View>
      ))}
    </View>
  );
}

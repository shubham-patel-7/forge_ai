import { describeSet, formatClock, formatSpan } from '@/workout/format';
import type { SetLog } from '@/workout/model';

const set = (patch: Partial<SetLog>): SetLog =>
  ({ id: 's', exercise_session_id: 'e', set_index: 0, set_type: 'working', status: 'completed', ...patch }) as SetLog;

describe('formatting', () => {
  it('shows a running clock', () => {
    expect(formatClock(5)).toBe('0:05');
    expect(formatClock(754)).toBe('12:34');
    expect(formatClock(3725)).toBe('1:02:05');
    expect(formatClock(-3)).toBe('0:00');
  });

  it('summarises time spent', () => {
    expect(formatSpan(2700)).toBe('45 min');
    expect(formatSpan(3900)).toBe('1 h 05 min');
  });

  it('describes sets in the person’s units', () => {
    expect(describeSet(set({ load_kg: 100, reps: 5, rir: 2 }), 'load_reps', 'metric')).toBe('100.0 kg × 5 · 2 in reserve');
    expect(describeSet(set({ load_kg: 45.36, reps: 5 }), 'load_reps', 'imperial')).toBe('100.0 lb × 5');
    expect(describeSet(set({ metrics: { modality: 'jump', contacts: 8 } }), 'jump', 'metric')).toBe('8 contacts');
    expect(describeSet(set({ duration_s: 1200, metrics: { modality: 'cardio_zone', zone: 2 } }), 'cardio_zone', 'metric')).toBe('20 min · zone 2');
    expect(describeSet(set({ status: 'skipped' }), 'timed', 'metric')).toBe('Skipped');
    expect(describeSet(set({ reps: 8, set_type: 'failure' }), 'bodyweight_reps', 'metric')).toBe('8 reps · to failure');
  });
});

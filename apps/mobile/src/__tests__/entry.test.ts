import { allowsFailure, asksRir, buildPatch, draftFrom, fieldsFor, rirChoices } from '@/workout/entry';

const metric = { system: 'metric' as const };
const imperial = { system: 'imperial' as const };

describe('building a set from what was typed', () => {
  it('weight and reps, converting pounds at the edge', () => {
    expect(buildPatch('load_reps', { load: '100', reps: '5' }, imperial).patch).toMatchObject({ reps: 5, load_kg: 45.36 });
    expect(buildPatch('load_reps', { load: '100,5', reps: '5' }, metric).patch?.load_kg).toBe(100.5);
  });

  it('asks for what is missing, in words', () => {
    expect(buildPatch('load_reps', { load: '100' }, metric).error).toBe('Enter reps.');
    expect(buildPatch('load_reps', { load: 'abc', reps: '5' }, metric).error).toBe('Weight must be a number.');
    expect(buildPatch('timed', {}, metric).error).toBe('Enter time.');
  });

  it('a sprint needs the distance or the time, either', () => {
    expect(buildPatch('distance_time', {}, metric).error).toBe('Enter the distance or the time.');
    expect(buildPatch('distance_time', { time: '4.2' }, metric).patch?.metrics).toMatchObject({ modality: 'distance_time', time_s: 4.2 });
    expect(buildPatch('distance_time', { distance: '30' }, metric).patch?.distance_m).toBe(30);
  });

  it('jumps record ground contacts, and free activity needs an effort between 1 and 10', () => {
    expect(buildPatch('jump', { contacts: '8' }, metric).patch?.metrics).toEqual({ modality: 'jump', contacts: 8 });
    expect(buildPatch('free_activity', { minutes: '30', rpe: '11' }, metric).error).toMatch(/between 1 and 10/);
    expect(buildPatch('free_activity', { minutes: '30', rpe: '6' }, metric).patch).toMatchObject({
      duration_s: 1800,
      metrics: { modality: 'free_activity', session_rpe: 6 },
    });
  });

  it('time-based work is entered in minutes and stored in seconds', () => {
    expect(buildPatch('cardio_zone', { minutes: '20', zone: '2' }, metric).patch).toMatchObject({ duration_s: 1200 });
    expect(buildPatch('mobility', { minutes: '7.5' }, metric).patch?.duration_s).toBe(450);
  });

  it('every modality has fields, and optional ones are not demanded', () => {
    const all = ['load_reps','bodyweight_reps','assisted_reps','timed','distance_time','jump','throw','cardio_zone','mobility','free_activity'] as const;
    for (const m of all) expect(fieldsFor(m, metric).length).toBeGreaterThan(0);
    expect(buildPatch('throw', { reps: '6' }, metric).patch).toMatchObject({ reps: 6 });
  });
});

describe('reps in reserve and failure', () => {
  it('is asked only on strength-style working sets', () => {
    expect(asksRir('load_reps', { quality: false, setType: 'working' })).toBe(true);
    expect(asksRir('load_reps', { quality: false, setType: 'warmup' })).toBe(false);
    expect(asksRir('load_reps', { quality: true, setType: 'working' })).toBe(false);
    expect(asksRir('jump', { quality: false, setType: 'working' })).toBe(false);
  });

  it('heavy barbell lifts offer at least 1 in reserve and never failure', () => {
    expect(rirChoices(1)).toEqual([1, 2, 3, 4]);
    expect(rirChoices(0)).toEqual([0, 1, 2, 3, 4]);
    expect(allowsFailure({ quality: false, rirFloor: 1 })).toBe(false);
    expect(allowsFailure({ quality: true, rirFloor: 0 })).toBe(false);
    expect(allowsFailure({ quality: false, rirFloor: 0 })).toBe(true);
  });
});

describe('editing a saved set', () => {
  it('round-trips through text', () => {
    const built = buildPatch('assisted_reps', { assist: '20', reps: '6' }, metric).patch;
    expect(built).toBeDefined();
    expect(draftFrom(built as NonNullable<typeof built>, metric.system)).toMatchObject({ assist: '20', reps: '6' });
  });

  it('shows pounds when the person uses pounds', () => {
    expect(draftFrom({ reps: 5, load_kg: 45.36, duration_s: null, distance_m: null, metrics: null }, 'imperial').load).toBe('100');
  });
});

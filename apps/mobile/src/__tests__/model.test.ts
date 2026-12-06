import type { ExerciseSummary, ProgramDay } from '@/workout/model';
import * as m from '@/workout/model';

let counter = 0;
const clock = (now = 1_000_000): m.Clock => ({ now, id: () => `id-${(counter += 1)}` });
const summary = (id: string, modality = 'load_reps'): ExerciseSummary =>
  ({ id, name: id, logging_modality: modality, rir_floor: 0 }) as unknown as ExerciseSummary;
const day = (slots: [string, number][]): ProgramDay =>
  ({
    id: 'day-1',
    title: 'Upper',
    intensity_tag: 'moderate',
    slots: slots.map(([name, sets]) => ({
      resolved_exercise: summary(name),
      prescription: { sets, rest_s: 90 },
      quality_over_fatigue: false,
    })),
  }) as unknown as ProgramDay;
const where = { localDate: '2026-12-07', timezone: 'Asia/Kolkata' };

describe('starting', () => {
  it('builds the session, its pending sets and a start request that match', () => {
    const { session, entries } = m.startSession(day([['bench', 3], ['row', 2]]), clock(), where);
    expect(session.exercises.map((e) => e.sets.length)).toEqual([3, 2]);
    expect(session.exercises.flatMap((e) => e.sets).every((s) => s.status === 'pending')).toBe(true);
    const [start, ops] = entries;
    expect(start?.kind).toBe('start');
    if (start?.kind === 'start') {
      expect(start.body.exercise_session_ids).toEqual(session.exercises.map((e) => e.id));
      expect(start.body.program_day_id).toBe('day-1');
    }
    expect(ops?.kind === 'ops' && ops.ops.length).toBe(5);
  });

  it('starts a free session with no exercises', () => {
    const { session, entries } = m.startSession(null, clock(), where);
    expect(session.exercises).toEqual([]);
    expect(entries).toHaveLength(1);
  });
});

describe('derived values are never stored', () => {
  const base = () => m.startSession(day([['bench', 2]]), clock(), where).session;

  it('an exercise is done only when no set is pending', () => {
    let s = base();
    const e = s.exercises[0] as m.LocalExercise;
    expect(m.exerciseDone(e)).toBe(false);
    s = m.editSet(s, e.id, e.sets[0]?.id as string, { status: 'completed', reps: 5, load_kg: 100 }, clock()).session;
    expect(m.exerciseDone(s.exercises[0] as m.LocalExercise)).toBe(false);
    s = m.editSet(s, e.id, e.sets[1]?.id as string, { status: 'skipped' }, clock()).session;
    expect(m.exerciseDone(s.exercises[0] as m.LocalExercise)).toBe(true);
  });

  it('skipping the whole exercise finishes it', () => {
    const s = base();
    const e = s.exercises[0] as m.LocalExercise;
    expect(m.exerciseDone(m.skipExercise(s, e.id, true, clock()).session.exercises[0] as m.LocalExercise)).toBe(true);
    expect(m.progressPct(m.skipExercise(s, e.id, true, clock()).session)).toBe(100);
  });

  it('progress counts resolved working sets against the plan', () => {
    let s = base();
    const e = s.exercises[0] as m.LocalExercise;
    expect(m.progressPct(s)).toBe(0);
    s = m.editSet(s, e.id, e.sets[0]?.id as string, { status: 'completed', reps: 5, load_kg: 100 }, clock()).session;
    expect(m.progressPct(s)).toBe(50);
  });

  it('warm-ups, skipped and pending sets never count towards the totals', () => {
    let s = base();
    const e = s.exercises[0] as m.LocalExercise;
    s = m.addSet(s, e.id, 'warmup', clock()).session;
    const warm = (s.exercises[0] as m.LocalExercise).sets[2] as m.SetLog;
    s = m.editSet(s, e.id, warm.id, { status: 'completed', reps: 10, load_kg: 20 }, clock()).session;
    s = m.editSet(s, e.id, e.sets[0]?.id as string, { status: 'completed', reps: 5, load_kg: 100 }, clock()).session;
    s = m.editSet(s, e.id, e.sets[1]?.id as string, { status: 'skipped' }, clock()).session;
    expect(m.totals(s)).toEqual({ workingSets: 1, volumeKg: 500 });
  });
});

describe('editing a set', () => {
  it('stamps each edit strictly later than the last, even within one millisecond', () => {
    let s = m.startSession(day([['bench', 1]]), clock(5_000), where).session;
    const e = s.exercises[0] as m.LocalExercise;
    const id = e.sets[0]?.id as string;
    const first = m.editSet(s, e.id, id, { reps: 5 }, clock(5_000));
    const second = m.editSet(first.session, e.id, id, { reps: 6 }, clock(5_000));
    const t = (c: m.Change) => Date.parse((c.session.exercises[0]?.sets[0] as m.SetLog).client_updated_at);
    expect(t(second)).toBeGreaterThan(t(first));
    const op = second.entries[0];
    expect(op?.kind === 'ops' && op.ops[0]?.op).toBe('upsert_set');
  });

  it('gives a new set the next free position and a delete says which exercise it was in', () => {
    let s = m.startSession(day([['bench', 2]]), clock(), where).session;
    const e = s.exercises[0] as m.LocalExercise;
    s = m.addSet(s, e.id, 'working', clock()).session;
    expect((s.exercises[0] as m.LocalExercise).sets.map((x) => x.set_index)).toEqual([0, 1, 2]);
    const gone = m.removeSet(s, e.id, e.sets[0]?.id as string, clock());
    const entry = gone.entries[0];
    expect(entry?.kind === 'ops' && entry.ops[0]).toMatchObject({ op: 'delete_set', exercise_session_id: e.id });
    s = m.addSet(gone.session, e.id, 'working', clock()).session;
    expect((s.exercises[0] as m.LocalExercise).sets.map((x) => x.set_index)).toEqual([1, 2, 3]);
  });
});

describe('the session', () => {
  it('counts only active time across pauses', () => {
    let s = m.startSession(null, clock(0), where).session;
    s = m.pause(s, clock(60_000)).session; // 60 s worked
    expect(m.activeSeconds(s, 600_000)).toBe(60);
    s = m.resume(s, clock(700_000)).session;
    expect(m.activeSeconds(s, 730_000)).toBe(90);
    const done = m.finish(s, clock(760_000));
    expect(done.session.status).toBe('completed');
    const entry = done.entries[0];
    expect(entry?.kind === 'complete' && entry.body.active_duration_s).toBe(120);
    expect(m.finish(done.session, clock(900_000)).entries).toEqual([]); // finishing twice does nothing
  });

  it('a swap keeps the planned exercise and says why', () => {
    const s = m.startSession(day([['bench', 1]]), clock(), where).session;
    const e = s.exercises[0] as m.LocalExercise;
    const swapped = m.swapExercise(s, e.id, summary('db-bench'), 'bar taken', clock()).session.exercises[0] as m.LocalExercise;
    expect(swapped.planned.id).toBe('bench');
    expect(swapped.performed.id).toBe('db-bench');
    expect(swapped.reason).toBe('bar taken');
  });

  it('reorders by one place and ignores the ends', () => {
    const s = m.startSession(day([['a', 1], ['b', 1], ['c', 1]]), clock(), where).session;
    const [a, , c] = s.exercises as [m.LocalExercise, m.LocalExercise, m.LocalExercise];
    expect(m.moveExercise(s, a.id, -1, clock()).entries).toEqual([]);
    const moved = m.moveExercise(s, a.id, 1, clock());
    expect(moved.session.exercises.map((e) => e.planned.id)).toEqual(['b', 'a', 'c']);
    expect(moved.session.exercises.map((e) => e.position)).toEqual([0, 1, 2]);
    expect(m.moveExercise(moved.session, c.id, 1, clock()).entries).toEqual([]);
  });

  it('adding an exercise queues it before its first set', () => {
    const s = m.startSession(null, clock(), where).session;
    const { session, entries } = m.addExercise(s, summary('plank', 'timed'), clock());
    expect(session.exercises).toHaveLength(1);
    const ops = entries.flatMap((x) => (x.kind === 'ops' ? x.ops.map((o) => o.op) : []));
    expect(ops).toEqual(['add_exercise', 'upsert_set']);
  });
});

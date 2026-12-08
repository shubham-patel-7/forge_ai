import type { Schemas } from '@forge/api-client';

/**
 * The workout as the phone holds it. Every change is a pure function that returns the new
 * session and the queue entries to send; nothing here touches storage or the network, so the
 * rules are testable and the same on every screen (ADR 0003).
 */

export type SetLog = Schemas['SetLog'];
export type ExerciseSummary = Schemas['ExerciseSummary'];
export type Prescription = Schemas['Prescription'];
export type ProgramDay = Schemas['ProgramDay'];
export type StartBody = Schemas['StartWorkoutRequest'];
export type CompleteBody = Schemas['CompleteWorkoutRequest'];
export type Op =
  | Schemas['UpsertSetOp']
  | Schemas['DeleteSetOp']
  | Schemas['SwapExerciseOp']
  | Schemas['AddExerciseOp']
  | Schemas['ReorderOp']
  | Schemas['FlagExerciseOp']
  | Schemas['SessionStateOp'];

export type NewEntry =
  | { kind: 'start'; body: StartBody }
  | { kind: 'ops'; ops: Op[] }
  | { kind: 'complete'; sessionId: string; body: CompleteBody }
  /** A food log entry: idempotent on the server through its own id and client_op_id. */
  | { kind: 'food'; body: Schemas['FoodLogInput'] };

export interface LocalExercise {
  id: string;
  position: number;
  planned: ExerciseSummary;
  performed: ExerciseSummary;
  reason: string | null;
  modality: Schemas['ExerciseSession']['logging_modality'];
  prescription: Prescription;
  quality: boolean;
  pain: boolean;
  skipped: boolean;
  sets: SetLog[];
}

export interface LocalSession {
  id: string;
  status: 'active' | 'paused' | 'completed';
  programDayId: string | null;
  title: string | null;
  intensity: string | null;
  localDate: string;
  timezone: string;
  startedAt: string;
  completedAt: string | null;
  /** Active time before the current stretch, in ms. */
  activeMs: number;
  /** When the current stretch began; null while paused or finished. */
  resumedAt: number | null;
  exercises: LocalExercise[];
  rest: { endsAt: number; notificationId: string | null } | null;
}

export interface Change {
  session: LocalSession;
  entries: NewEntry[];
}

export interface Clock {
  now: number;
  id: () => string;
}

const WORKING = ['working', 'drop', 'failure'];
const iso = (ms: number) => new Date(ms).toISOString();
const opBase = (clock: Clock) => ({ client_op_id: clock.id(), client_updated_at: iso(clock.now) });

/** Edits to one set are stamped strictly later than the last, so the newest always wins. */
const stamp = (previous: string, now: number) => iso(Math.max(now, Date.parse(previous) + 1));

export const plannedSets = (p: Prescription): number => Math.max(1, p.sets ?? 1);

const blankSet = (exerciseId: string, index: number, type: SetLog['set_type'], clock: Clock): SetLog => ({
  id: clock.id(),
  exercise_session_id: exerciseId,
  set_index: index,
  set_type: type,
  status: 'pending',
  reps: null,
  load_kg: null,
  duration_s: null,
  distance_m: null,
  rir: null,
  rpe: null,
  metrics: null,
  pain_flag: false,
  notes: null,
  client_updated_at: iso(clock.now),
});

const upsert = (set: SetLog, clock: Clock): Op => ({
  op: 'upsert_set',
  ...opBase(clock),
  client_updated_at: set.client_updated_at,
  set,
});

function mapExercise(session: LocalSession, exerciseId: string, change: (e: LocalExercise) => LocalExercise): LocalSession {
  return { ...session, exercises: session.exercises.map((e) => (e.id === exerciseId ? change(e) : e)) };
}

const exercise = (session: LocalSession, id: string): LocalExercise => {
  const found = session.exercises.find((e) => e.id === id);
  if (!found) throw new Error(`Unknown exercise ${id}`);
  return found;
};

// --- Starting and finishing -------------------------------------------------------------

/** Starts from a planned day (as last seen online) or, with no day, a free session. */
export function startSession(
  day: ProgramDay | null,
  clock: Clock,
  where: { localDate: string; timezone: string },
): Change {
  const slots = (day?.slots ?? []).filter((s) => s.resolved_exercise);
  const sessionId = clock.id();
  const exercises: LocalExercise[] = slots.map((slot, position) => {
    const id = clock.id();
    const resolved = slot.resolved_exercise as ExerciseSummary;
    const count = plannedSets(slot.prescription);
    return {
      id,
      position,
      planned: resolved,
      performed: resolved,
      reason: null,
      modality: resolved.logging_modality,
      prescription: slot.prescription,
      quality: slot.quality_over_fatigue,
      pain: false,
      skipped: false,
      sets: Array.from({ length: count }, (_, i) => blankSet(id, i, 'working', clock)),
    };
  });
  const session: LocalSession = {
    id: sessionId,
    status: 'active',
    programDayId: day?.id ?? null,
    title: day?.title ?? null,
    intensity: day?.intensity_tag ?? null,
    localDate: where.localDate,
    timezone: where.timezone,
    startedAt: iso(clock.now),
    completedAt: null,
    activeMs: 0,
    resumedAt: clock.now,
    exercises,
    rest: null,
  };
  const start: NewEntry = {
    kind: 'start',
    body: {
      id: sessionId,
      program_day_id: day?.id ?? null,
      local_date: where.localDate,
      timezone: where.timezone,
      started_at: session.startedAt,
      exercise_session_ids: exercises.map((e) => e.id),
    },
  };
  const ops = exercises.flatMap((e) => e.sets.map((s) => upsert(s, clock)));
  return { session, entries: ops.length > 0 ? [start, { kind: 'ops', ops }] : [start] };
}

export function activeSeconds(session: LocalSession, now: number): number {
  const running = session.resumedAt === null ? 0 : Math.max(0, now - session.resumedAt);
  return Math.round((session.activeMs + running) / 1000);
}

export function pause(session: LocalSession, clock: Clock): Change {
  if (session.status !== 'active') return { session, entries: [] };
  const next: LocalSession = {
    ...session,
    status: 'paused',
    activeMs: session.activeMs + (session.resumedAt === null ? 0 : clock.now - session.resumedAt),
    resumedAt: null,
    rest: null,
  };
  return { session: next, entries: [{ kind: 'ops', ops: [stateOp(next, 'paused', clock)] }] };
}

export function resume(session: LocalSession, clock: Clock): Change {
  if (session.status !== 'paused') return { session, entries: [] };
  const next: LocalSession = { ...session, status: 'active', resumedAt: clock.now };
  return { session: next, entries: [{ kind: 'ops', ops: [stateOp(next, 'active', clock)] }] };
}

const stateOp = (session: LocalSession, status: 'active' | 'paused', clock: Clock): Op => ({
  op: 'session_state',
  ...opBase(clock),
  workout_session_id: session.id,
  status,
  active_duration_s: activeSeconds(session, clock.now),
});

export function finish(session: LocalSession, clock: Clock): Change {
  if (session.status === 'completed') return { session, entries: [] };
  const seconds = activeSeconds(session, clock.now);
  const next: LocalSession = {
    ...session,
    status: 'completed',
    completedAt: iso(clock.now),
    activeMs: seconds * 1000,
    resumedAt: null,
    rest: null,
  };
  return {
    session: next,
    entries: [
      { kind: 'complete', sessionId: session.id, body: { completed_at: iso(clock.now), active_duration_s: seconds } },
    ],
  };
}

// --- Sets -------------------------------------------------------------------------------

type SetPatch = Partial<
  Pick<SetLog, 'reps' | 'load_kg' | 'duration_s' | 'distance_m' | 'rir' | 'rpe' | 'metrics' | 'notes' | 'pain_flag' | 'set_type'>
>;

/** Changes one set. `status` is part of the patch so completing is just an edit. */
export function editSet(
  session: LocalSession,
  exerciseId: string,
  setId: string,
  patch: SetPatch & { status?: SetLog['status'] },
  clock: Clock,
): Change {
  let updated: SetLog | null = null;
  const next = mapExercise(session, exerciseId, (e) => ({
    ...e,
    sets: e.sets.map((s) => {
      if (s.id !== setId) return s;
      updated = { ...s, ...patch, client_updated_at: stamp(s.client_updated_at, clock.now) };
      return updated;
    }),
  }));
  if (!updated) return { session, entries: [] };
  return { session: next, entries: [{ kind: 'ops', ops: [upsert(updated, clock)] }] };
}

export function addSet(session: LocalSession, exerciseId: string, type: 'warmup' | 'working', clock: Clock): Change {
  const target = exercise(session, exerciseId);
  const index = Math.max(-1, ...target.sets.map((s) => s.set_index)) + 1;
  const created = blankSet(exerciseId, index, type, clock);
  return {
    session: mapExercise(session, exerciseId, (e) => ({ ...e, sets: [...e.sets, created] })),
    entries: [{ kind: 'ops', ops: [upsert(created, clock)] }],
  };
}

export function removeSet(session: LocalSession, exerciseId: string, setId: string, clock: Clock): Change {
  const op: Op = { op: 'delete_set', ...opBase(clock), set_id: setId, exercise_session_id: exerciseId };
  return {
    session: mapExercise(session, exerciseId, (e) => ({ ...e, sets: e.sets.filter((s) => s.id !== setId) })),
    entries: [{ kind: 'ops', ops: [op] }],
  };
}

// --- Exercises --------------------------------------------------------------------------

export function skipExercise(session: LocalSession, exerciseId: string, skipped: boolean, clock: Clock): Change {
  const op: Op = { op: 'flag_exercise', ...opBase(clock), exercise_session_id: exerciseId, skipped };
  return { session: mapExercise(session, exerciseId, (e) => ({ ...e, skipped })), entries: [{ kind: 'ops', ops: [op] }] };
}

export function flagPain(session: LocalSession, exerciseId: string, pain: boolean, clock: Clock): Change {
  const op: Op = { op: 'flag_exercise', ...opBase(clock), exercise_session_id: exerciseId, pain_flag: pain };
  return { session: mapExercise(session, exerciseId, (e) => ({ ...e, pain })), entries: [{ kind: 'ops', ops: [op] }] };
}

export function moveExercise(session: LocalSession, exerciseId: string, by: -1 | 1, clock: Clock): Change {
  const list = [...session.exercises];
  const from = list.findIndex((e) => e.id === exerciseId);
  const to = from + by;
  if (from < 0 || to < 0 || to >= list.length) return { session, entries: [] };
  [list[from], list[to]] = [list[to] as LocalExercise, list[from] as LocalExercise];
  const exercises = list.map((e, position) => ({ ...e, position }));
  const op: Op = {
    op: 'reorder',
    ...opBase(clock),
    workout_session_id: session.id,
    exercise_session_ids: exercises.map((e) => e.id),
  };
  return { session: { ...session, exercises }, entries: [{ kind: 'ops', ops: [op] }] };
}

/** The planned exercise stays; the performed one and the reason are recorded (rule 6). */
export function swapExercise(session: LocalSession, exerciseId: string, to: ExerciseSummary, reason: string, clock: Clock): Change {
  const op: Op = {
    op: 'swap_exercise',
    ...opBase(clock),
    exercise_session_id: exerciseId,
    performed_exercise_id: to.id,
    reason,
  };
  const next = mapExercise(session, exerciseId, (e) => ({
    ...e,
    performed: to,
    modality: to.logging_modality,
    reason: to.id === e.planned.id ? null : reason,
  }));
  return { session: next, entries: [{ kind: 'ops', ops: [op] }] };
}

export function addExercise(session: LocalSession, summary: ExerciseSummary, clock: Clock): Change {
  const id = clock.id();
  const position = session.exercises.length;
  const added: LocalExercise = {
    id,
    position,
    planned: summary,
    performed: summary,
    reason: null,
    modality: summary.logging_modality,
    prescription: {} as Prescription,
    quality: false,
    pain: false,
    skipped: false,
    sets: [],
  };
  const op: Op = {
    op: 'add_exercise',
    ...opBase(clock),
    exercise_session_id: id,
    workout_session_id: session.id,
    exercise_id: summary.id,
    position,
  };
  const withSet = addSet({ ...session, exercises: [...session.exercises, added] }, id, 'working', clock);
  return { session: withSet.session, entries: [{ kind: 'ops', ops: [op] }, ...withSet.entries] };
}

/** Rebuilds a session from what the server holds (a second device, or a reinstall). */
export function fromServer(ws: Schemas['WorkoutSession'], now: number): LocalSession {
  return {
    id: ws.id,
    status: ws.status === 'abandoned' ? 'completed' : ws.status,
    programDayId: ws.program_day_id,
    title: null,
    intensity: ws.intensity_tag,
    localDate: ws.local_date,
    timezone: ws.timezone,
    startedAt: ws.started_at,
    completedAt: ws.completed_at,
    activeMs: ws.active_duration_s * 1000,
    resumedAt: ws.status === 'active' ? now : null,
    exercises: ws.exercises.map((e) => ({
      id: e.id,
      position: e.position,
      planned: e.planned_exercise,
      performed: e.performed_exercise,
      reason: e.substitution_reason,
      modality: e.logging_modality,
      prescription: e.prescription_snapshot,
      quality: e.quality_over_fatigue,
      pain: e.pain_flag,
      skipped: e.skipped,
      sets: e.sets,
    })),
    rest: null,
  };
}

export function startRest(session: LocalSession, seconds: number, now: number, notificationId: string | null): LocalSession {
  return { ...session, rest: { endsAt: now + seconds * 1000, notificationId } };
}

export const clearRest = (session: LocalSession): LocalSession => ({ ...session, rest: null });

// --- Derived values: never stored (rule 7) ------------------------------------------------

const working = (e: LocalExercise) => e.sets.filter((s) => WORKING.includes(s.set_type));

export function exerciseDone(e: LocalExercise): boolean {
  return e.skipped || (e.sets.length > 0 && e.sets.every((s) => s.status !== 'pending'));
}

export function progressPct(session: LocalSession): number {
  let total = 0;
  let resolved = 0;
  for (const e of session.exercises) {
    const mine = working(e);
    const planned = Math.max(e.prescription.sets ?? 0, mine.length);
    total += planned;
    resolved += e.skipped ? planned : mine.filter((s) => s.status !== 'pending').length;
  }
  return total === 0 ? 0 : Math.round((1000 * resolved) / total) / 10;
}

/** Completed working sets and their volume. Warm-ups never count (science spec §4). */
export function totals(session: LocalSession): { workingSets: number; volumeKg: number | null } {
  const sets = session.exercises.flatMap((e) =>
    working(e)
      .filter((s) => s.status === 'completed')
      .map((s) => ({ s, modality: e.modality })),
  );
  const loaded = sets.filter(({ s, modality }) => modality === 'load_reps' && s.load_kg != null && s.reps != null);
  return {
    workingSets: sets.length,
    volumeKg: loaded.length ? Math.round(loaded.reduce((sum, { s }) => sum + (s.load_kg ?? 0) * (s.reps ?? 0), 0) * 100) / 100 : null,
  };
}

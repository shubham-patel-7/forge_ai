import * as Notifications from 'expo-notifications';
import { useSyncExternalStore } from 'react';
import { AppState } from 'react-native';

import { ApiError, NetworkError } from '@/api/client';
import { deviceTimezone, forge, localDate, type Recommendation, type TodayWorkout } from '@/api/forge';
import { LocalStore } from '@/db/local';
import { uuid7 } from '@/lib/uuid';
import { SyncEngine, type Rejection, type Remote } from '@/sync/engine';
import * as model from '@/workout/model';
import type { Change, Clock, ExerciseSummary, LocalSession } from '@/workout/model';
import type { Schemas } from '@forge/api-client';

/**
 * The one place that holds the live workout for the screens. Every action: change the session
 * with a pure function, save it and its queue entries together, then try to send. The screens
 * only ever read `useWorkout()`; nothing waits on the network (rule: the tracker works offline).
 */

export type SyncState = 'synced' | 'pending' | 'offline';

export interface WorkoutState {
  ready: boolean;
  session: LocalSession | null;
  sync: SyncState;
  pending: number;
  rejections: Rejection[];
}

const remote: Remote = {
  async start(body) {
    await forge.startWorkout(body);
  },
  sendOps: async (ops) => (await forge.sendSetOperations(ops)).results,
  async complete(id, body) {
    await forge.completeWorkout(id, body);
  },
  async logFood(body) {
    await forge.logFood(body);
  },
};

type CachedToday = Pick<TodayWorkout, 'local_date' | 'day' | 'week_number' | 'phase_name'>;
type LastByExercise = Record<string, Schemas['LastPerformance']>;

let store: LocalStore | null = null;
let engine: SyncEngine | null = null;
let retryTimer: ReturnType<typeof setTimeout> | null = null;
let state: WorkoutState = { ready: false, session: null, sync: 'synced', pending: 0, rejections: [] };
const listeners = new Set<() => void>();

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }),
});

/** True while a workout is unfinished on this phone. */
export const hasLiveWorkout = (): boolean => !!state.session && state.session.status !== 'completed';

const clock = (): Clock => ({ now: Date.now(), id: () => uuid7() });

function publish(next: Partial<WorkoutState>) {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

export function useWorkout(): WorkoutState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

/** Call once the person is signed in. Reads what the phone holds, then tries to catch up. */
export async function startWorkoutRuntime(userId: string): Promise<void> {
  if (store?.userId === userId) return;
  store = await LocalStore.open(userId);
  engine = new SyncEngine(store, remote);
  await refresh();
  publish({ ready: true });
  AppState.addEventListener('change', (s) => {
    if (s === 'active') void flush().then(pullChanges);
  });
  void flush().then(adoptServerSession).then(pullChanges);
}

export function stopWorkoutRuntime(): void {
  if (retryTimer) clearTimeout(retryTimer);
  store = null;
  engine = null;
  state = { ready: false, session: null, sync: 'synced', pending: 0, rejections: [] };
  listeners.forEach((l) => l());
}

async function refresh() {
  if (!store) return;
  const [session, pending, rejections] = await Promise.all([store.latest(), store.pendingCount(), store.rejections()]);
  publish({ session, pending, rejections, sync: pending === 0 ? 'synced' : state.sync === 'offline' ? 'offline' : 'pending' });
}

export async function flush(): Promise<void> {
  if (!engine) return;
  const result = await engine.flush().catch(() => ({ state: 'idle' as const }));
  await refresh();
  if (retryTimer) clearTimeout(retryTimer);
  if (result.state === 'retry') {
    publish({ sync: 'offline' });
    retryTimer = setTimeout(() => void flush(), result.delayMs);
  }
}

/** A session started on another device (or before a reinstall) appears here once we are online. */
async function adoptServerSession() {
  if (!store || state.pending > 0) return;
  try {
    const live = await forge.activeWorkout();
    if (live && state.session?.id !== live.id) {
      const local = model.fromServer(live, Date.now());
      await store.putSession(local);
      await refresh();
    }
  } catch (error) {
    if (!(error instanceof NetworkError) && !(error instanceof ApiError)) throw error;
  }
}

/** The server changed this workout's exercises (a swap confirmed in the coach). Send the phone's
 * own changes first, then take the server's exercises; the timer and rest stay as the phone has them. */
export async function pullServerExercises(): Promise<void> {
  await flush();
  const local = state.session;
  if (!store || state.pending > 0 || !local) return;
  try {
    const live = await forge.activeWorkout();
    if (live?.id !== local.id) return;
    await store.putSession({ ...local, exercises: model.fromServer(live, Date.now()).exercises });
    await refresh();
  } catch (error) {
    if (!(error instanceof NetworkError) && !(error instanceof ApiError)) throw error;
  }
}

/** Read the change feed (ADR 0017). A workout changed elsewhere, such as on another phone or by a
 * confirmed coach swap, is taken from the server; other screens refetch when they are opened. */
export async function pullChanges(): Promise<void> {
  if (!store) return;
  try {
    let cursor = await store.getJson<string>('sync_cursor');
    let workoutChanged = false;
    for (let more = true; more; ) {
      const feed = await forge.syncChanges(cursor);
      workoutChanged ||= feed.changes.some((c) => c.resource === 'workout_session');
      cursor = feed.next_cursor ?? cursor;
      more = feed.has_more;
    }
    await store.setJson('sync_cursor', cursor);
    if (workoutChanged) {
      await adoptServerSession();
      await pullServerExercises();
    }
  } catch (error) {
    if (!(error instanceof NetworkError) && !(error instanceof ApiError)) throw error;
  }
}

async function apply(change: Change): Promise<void> {
  if (!store) return;
  await store.commit(change.session, change.entries);
  publish({ session: change.session, pending: state.pending + change.entries.length, sync: 'pending' });
  void flush();
}

const live = (): LocalSession => {
  if (!state.session) throw new Error('No workout in progress');
  return state.session;
};

// --- What the screens can do ----------------------------------------------------------------

export const dismissRejections = async () => {
  await store?.dismissRejections();
  await refresh();
};

/** Today's plan as last seen online; used only when it is still today where the person is. */
export async function cachedToday(): Promise<CachedToday | null> {
  const cached = await store?.getJson<CachedToday>('today');
  return cached && cached.local_date === localDate() ? cached : null;
}

export async function rememberToday(today: TodayWorkout): Promise<void> {
  await store?.setJson('today', {
    local_date: today.local_date,
    day: today.day,
    week_number: today.week_number,
    phase_name: today.phase_name,
  });
  const ids = (today.day?.slots ?? []).flatMap((s) => (s.resolved_exercise ? [s.resolved_exercise.id] : []));
  if (ids.length === 0) return;
  try {
    const [rows, recs] = await Promise.all([forge.lastPerformance(ids), forge.recommendations(ids)]);
    await store?.setJson('last', Object.fromEntries(rows.map((r) => [r.exercise_id, r])));
    await store?.setJson('recs', Object.fromEntries(recs.map((r) => [r.exercise_id, r])));
  } catch {
    // Previous-performance hints and suggestions are a convenience; the old copy stays.
  }
}

/** The stored next-session suggestion for an exercise, saved with today's plan for offline use. */
export async function recommendation(exerciseId: string): Promise<Recommendation | null> {
  const found = (await store?.getJson<Record<string, Recommendation>>('recs'))?.[exerciseId];
  return found?.id ? found : null;
}

export async function lastPerformance(exerciseId: string): Promise<Schemas['LastPerformance'] | null> {
  return (await store?.getJson<LastByExercise>('last'))?.[exerciseId] ?? null;
}

export async function startToday(day: Schemas['ProgramDay'] | null) {
  await apply(model.startSession(day, clock(), { localDate: localDate(), timezone: deviceTimezone() }));
}

export const editSet = (e: string, s: string, patch: Parameters<typeof model.editSet>[3]) =>
  apply(model.editSet(live(), e, s, patch, clock()));
export const addSet = (e: string, type: 'warmup' | 'working') => apply(model.addSet(live(), e, type, clock()));
export const removeSet = (e: string, s: string) => apply(model.removeSet(live(), e, s, clock()));
export const skipExercise = (e: string, skipped: boolean) => apply(model.skipExercise(live(), e, skipped, clock()));
export const flagPain = (e: string, pain: boolean) => apply(model.flagPain(live(), e, pain, clock()));
export const moveExercise = (e: string, by: -1 | 1) => apply(model.moveExercise(live(), e, by, clock()));
export const swapExercise = (e: string, to: ExerciseSummary, reason: string) =>
  apply(model.swapExercise(live(), e, to, reason, clock()));
export const addExercise = (summary: ExerciseSummary) => apply(model.addExercise(live(), summary, clock()));

// Equipment found missing during a workout: remembered for later swaps and sent as today's override.
// shortcut: kept in memory per session, so a restart forgets it; persist it if people ask.
const missing = new Map<string, Set<string>>();
export const missingToday = (sessionId: string): string[] => [...(missing.get(sessionId) ?? [])];
export async function markMissing(sessionId: string, slugs: string[]): Promise<void> {
  const all = new Set([...missingToday(sessionId), ...slugs]);
  missing.set(sessionId, all);
  try {
    const ids = Object.fromEntries((await forge.equipment()).map((e) => [e.slug, e.id]));
    await forge.notAccessibleToday({
      local_date: localDate(),
      workout_session_id: sessionId,
      not_accessible: [...all].map((slug) => ids[slug]).filter((id): id is string => !!id),
    });
  } catch {
    // Best effort: the swap itself is already queued, and later swaps send the list anyway.
  }
}

const spotterSeen = new Set<string>();
export const spotterAcknowledged = (sessionId: string) => spotterSeen.has(sessionId);
export const acknowledgeSpotter = (sessionId: string) => void spotterSeen.add(sessionId);
export const pendingChanges = () => state.pending;
export const pauseWorkout = () => apply(model.pause(live(), clock()));
export const resumeWorkout = () => apply(model.resume(live(), clock()));
export const finishWorkout = async () => {
  await cancelRest();
  await apply(model.finish(live(), clock()));
};

/** Food logs ride the same outbox as workouts, so logging works with no signal. */
export async function queueFoodLog(body: Schemas['FoodLogInput']): Promise<void> {
  if (!store) throw new Error('Not signed in');
  await store.append([{ kind: 'food', body }]);
  publish({ pending: state.pending + 1, sync: 'pending' });
  await flush();
}

// --- Rest timer: lives in the saved session so it survives a kill ---------------------------

export async function beginRest(seconds: number, exerciseName: string): Promise<void> {
  if (!store || seconds <= 0) return;
  const session = live();
  if (session.rest?.notificationId) await Notifications.cancelScheduledNotificationAsync(session.rest.notificationId).catch(() => {});
  let id: string | null = null;
  try {
    const { granted } = await Notifications.requestPermissionsAsync();
    if (granted) {
      id = await Notifications.scheduleNotificationAsync({
        content: { title: 'Rest is over', body: `Ready for ${exerciseName}.` },
        trigger: { type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL, seconds },
      });
    }
  } catch {
    // Without permission the timer still shows on screen.
  }
  // Read the session again: the set just logged may have been saved while we awaited above.
  const next = model.startRest(live(), seconds, Date.now(), id);
  await store.putSession(next);
  publish({ session: next });
}

export async function cancelRest(): Promise<void> {
  if (!store || !state.session?.rest) return;
  const id = state.session.rest.notificationId;
  if (id) await Notifications.cancelScheduledNotificationAsync(id).catch(() => {});
  const next = model.clearRest(state.session);
  await store.putSession(next);
  publish({ session: next });
}

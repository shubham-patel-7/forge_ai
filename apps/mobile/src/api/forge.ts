import type { Schemas } from '@forge/api-client';
import * as SecureStore from 'expo-secure-store';

import { createApiClient, type TokenStore, type Tokens } from './client';

export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');

const TOKEN_KEY = 'forge.session';
// Tokens stay in the iOS Keychain / Android Keystore, on this device only, never in backups.
const KEYCHAIN = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

const secureStore: TokenStore = {
  async load() {
    const raw = await SecureStore.getItemAsync(TOKEN_KEY, KEYCHAIN);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as Tokens;
    } catch {
      return null;
    }
  },
  save: (tokens) => SecureStore.setItemAsync(TOKEN_KEY, JSON.stringify(tokens), KEYCHAIN),
  clear: () => SecureStore.deleteItemAsync(TOKEN_KEY, KEYCHAIN),
};

const USER_KEY = 'forge.last-user';
/** The id of whoever is signed in, kept so an unfinished workout can open with no signal. */
export const rememberUser = (id: string) => SecureStore.setItemAsync(USER_KEY, id, KEYCHAIN);
export const lastUser = () => SecureStore.getItemAsync(USER_KEY, KEYCHAIN);

let sessionEnded: () => void = () => {};
/** The session provider registers here to hear when the server ends the session. */
export function onSessionEnded(listener: () => void): void {
  sessionEnded = listener;
}

export const api = createApiClient({
  baseUrl: API_URL,
  store: secureStore,
  onSessionEnded: () => sessionEnded(),
});

const V1 = '/api/v1';

export type Profile = Schemas['Profile'];
export type Preferences = Schemas['Preferences'];
export type Assessment = Schemas['Assessment'];
export type ScreeningResult = Schemas['ScreeningResult'];
export type ScreeningKind = Schemas['ScreeningSubmission']['kind'];
export type Consent = Schemas['Consent'];
export type ExportJob = Schemas['ExportJob'];
export type User = Schemas['User'];
export type MeasurementMetric = Schemas['Measurement']['metric'];
export type LabelledValue = Schemas['LabelledValue'];
export type ExerciseSummary = Schemas['ExerciseSummary'];
export type Exercise = Schemas['Exercise'];
export type Program = Schemas['Program'];
export type ProgramSummary = Schemas['ProgramSummary'];
export type ProgramDay = Schemas['ProgramDay'];
export type Slot = Schemas['Slot'];
export type TodayWorkout = Schemas['TodayWorkout'];
export type EquipmentItem = Schemas['EquipmentItem'];
export type EquipmentState = Schemas['UserEquipmentEntry']['state'];
export type Alternative = Schemas['Alternative'];
export type LimitationTag = Schemas['Limitations']['active'][number];
export type LoggingModality = ExerciseSummary['logging_modality'];
export type Recommendation = Schemas['Recommendation'];
export type PersonalRecord = Schemas['PersonalRecord'];
export type RecoveryLogInput = Schemas['RecoveryLogInput'];
export type Goal = Schemas['Goal'];
export type MacroTargets = Schemas['MacroTargets'];
export type Maintenance = Schemas['Maintenance'];
export type HabitTarget = Schemas['HabitTarget'];
export type WeightLog = Schemas['WeightLog'];
export type FoodSummary = Schemas['FoodSummary'];
export type Food = Schemas['Food'];
export type FoodLog = Schemas['FoodLog'];
export type DayLog = Schemas['DayLog'];
export type MealSlot = Schemas['FoodLogInput']['meal_slot'];
export type Recipe = Schemas['Recipe'];
export type SavedMeal = Schemas['SavedMeal'];
export type DietPlan = Schemas['DietPlan'];
export type DietPlanItem = Schemas['DietPlanItem'];
export type DietPlanRequest = Schemas['DietPlanRequest'];
export type Insight = Schemas['Insight'];
export type PendingAction = Schemas['PendingAction'];
export type CoachMessage = Schemas['CoachMessage'];

/** The legal documents do not exist yet; consents record this draft marker honestly. */
export const DOCUMENT_VERSION = 'draft-1';

export function deviceTimezone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
}

/** Today's date where the user is, not in UTC (daily logs are keyed by local date). */
export function localDate(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export const forge = {
  async register(input: { email: string; password: string; dateOfBirth: string; marketing: boolean }) {
    const consent = (purpose: Schemas['ConsentInput']['purpose'], granted = true) => ({
      purpose,
      document_version: DOCUMENT_VERSION,
      granted,
    });
    const body: Schemas['RegisterRequest'] = {
      email: input.email,
      password: input.password,
      date_of_birth: input.dateOfBirth,
      timezone: deviceTimezone(),
      consents: [
        consent('terms'),
        consent('health_data'),
        ...(input.marketing ? [consent('marketing')] : []),
      ],
    };
    const pair = await api.request<Schemas['TokenPair']>('POST', `${V1}/auth/register`, {
      anonymous: true,
      body,
    });
    await api.setTokens(pair);
  },

  async login(email: string, password: string) {
    const body: Schemas['LoginRequest'] = { email, password, device_label: 'iPhone' };
    const pair = await api.request<Schemas['TokenPair']>('POST', `${V1}/auth/login`, {
      anonymous: true,
      body,
    });
    await api.setTokens(pair);
  },

  async logout() {
    try {
      await api.request<void>('POST', `${V1}/auth/logout`);
    } finally {
      await api.clearTokens();
    }
  },

  me: () => api.request<User>('GET', `${V1}/users/me`),
  deleteAccount: () => api.request<Schemas['Accepted']>('DELETE', `${V1}/users/me`),

  profile: () => api.request<Profile>('GET', `${V1}/profile`),
  saveProfile: (body: Profile) => api.request<Profile>('PUT', `${V1}/profile`, { body }),

  preferences: () => api.request<Preferences>('GET', `${V1}/users/me/preferences`),
  savePreferences: (body: Preferences) =>
    api.request<Preferences>('PUT', `${V1}/users/me/preferences`, { body }),

  consents: () => api.request<Consent[]>('GET', `${V1}/users/me/consents`),
  recordConsent: (purpose: Consent['purpose'], granted: boolean) =>
    api.request<Consent>('POST', `${V1}/users/me/consents`, {
      body: { purpose, document_version: DOCUMENT_VERSION, granted },
    }),

  screening: () => api.request<ScreeningResult[]>('GET', `${V1}/profile/screening`),
  submitScreening: (body: Schemas['ScreeningSubmission']) =>
    api.request<ScreeningResult[]>('POST', `${V1}/profile/screening`, { body }),
  confirmClearance: () =>
    api.request<ScreeningResult>('POST', `${V1}/profile/screening/clearance`, {
      body: { confirmed: true },
    }),

  assessment: () => api.request<Assessment>('GET', `${V1}/profile/assessment`),

  logWeight: (weightKg: number) =>
    api.request<Schemas['WeightLog']>('POST', `${V1}/nutrition/weight-log`, {
      body: {
        local_date: localDate(),
        timezone: deviceTimezone(),
        weight_kg: weightKg,
        source: 'user_entered',
        day_flag: 'none',
      },
    }),
  latestWeight: async () => {
    const page = await api.request<Schemas['Page_WeightLog_']>('GET', `${V1}/nutrition/weight-log`, {
      query: { limit: 1 },
    });
    return page.items[0] ?? null;
  },

  saveMeasurement: (metric: MeasurementMetric, value: number) =>
    api.request<Schemas['Measurement']>('PUT', `${V1}/profile/measurements`, {
      body: {
        local_date: localDate(),
        timezone: deviceTimezone(),
        metric,
        value,
        source: 'user_entered',
      },
    }),

  exercises: (query: {
    q?: string;
    muscle?: string;
    available_only?: boolean;
    favourites_only?: boolean;
    cursor?: string;
  }) =>
    api.request<Schemas['Page_ExerciseSummary_']>('GET', `${V1}/exercises`, {
      query: {
        q: query.q || undefined,
        muscle: query.muscle,
        available_only: query.available_only ? 'true' : undefined,
        favourites_only: query.favourites_only ? 'true' : undefined,
        cursor: query.cursor,
      },
    }),
  exercise: (id: string) => api.request<Exercise>('GET', `${V1}/exercises/${id}`),
  createExercise: (body: Schemas['ExerciseCreate']) =>
    api.request<Exercise>('POST', `${V1}/exercises`, { body }),
  deleteExercise: (id: string) => api.request<void>('DELETE', `${V1}/exercises/${id}`),
  setFavourite: (id: string, on: boolean) =>
    on
      ? api.request<void>('PUT', `${V1}/exercises/${id}/favourite`, { body: { sentiment: 'favourite' } })
      : api.request<void>('DELETE', `${V1}/exercises/${id}/favourite`),

  equipment: () => api.request<EquipmentItem[]>('GET', `${V1}/equipment`),
  myEquipment: async () =>
    (await api.request<Schemas['EquipmentProfile']>('GET', `${V1}/equipment/profile`)).items,
  saveEquipment: (items: Schemas['UserEquipmentEntry'][]) =>
    api.request<Schemas['EquipmentProfile']>('PUT', `${V1}/equipment/profile`, { body: { items } }),
  notAccessibleToday: (body: Schemas['EquipmentOverrides']) =>
    api.request<Schemas['EquipmentOverrides']>('PUT', `${V1}/equipment/overrides`, { body }),
  alternatives: (body: Schemas['AlternativesRequest']) =>
    api.request<Schemas['AlternativesResponse']>('POST', `${V1}/exercises/alternatives`, { body }),
  limitations: async () =>
    (await api.request<Schemas['Limitations']>('GET', `${V1}/profile/limitations`)).active,
  saveLimitations: (active: LimitationTag[]) =>
    api.request<Schemas['Limitations']>('PUT', `${V1}/profile/limitations`, { body: { active } }),

  programs: async () =>
    (await api.request<Schemas['Page_ProgramSummary_']>('GET', `${V1}/programs`)).items,
  programLibrary: () => api.request<ProgramSummary[]>('GET', `${V1}/programs/library`),
  startLibrary: (id: string) => api.request<Program>('POST', `${V1}/programs/library/${id}/start`),
  program: (id: string) => api.request<Program>('GET', `${V1}/programs/${id}`),
  generateProgram: (body: Schemas['GenerateRequest']) =>
    api.request<Schemas['GenerateResponse']>('POST', `${V1}/programs/generate`, { body }),
  activateProgram: (id: string) => api.request<Program>('POST', `${V1}/programs/${id}/activate`),
  editProgram: (id: string, body: Schemas['ProgramWrite']) =>
    api.request<Program>('PATCH', `${V1}/programs/${id}`, { body }),
  archiveProgram: (id: string) => api.request<void>('DELETE', `${V1}/programs/${id}`),
  today: () =>
    api.request<TodayWorkout>('GET', `${V1}/workouts/today`, {
      query: { local_date: localDate(), timezone: deviceTimezone() },
    }),

  activeWorkout: () => api.request<Schemas['WorkoutSession'] | null>('GET', `${V1}/workouts/active`),
  syncChanges: (cursor: string | null) =>
    api.request<Schemas['ChangeFeed']>('GET', `${V1}/sync/changes`, { query: { cursor: cursor ?? undefined } }),
  workout: (id: string) => api.request<Schemas['WorkoutSession']>('GET', `${V1}/workouts/${id}`),
  workoutHistory: (cursor?: string) =>
    api.request<Schemas['Page_WorkoutSummary_']>('GET', `${V1}/workouts/history`, { query: { cursor } }),
  startWorkout: (body: Schemas['StartWorkoutRequest']) =>
    api.request<Schemas['WorkoutSession']>('POST', `${V1}/workouts/start`, { body }),
  sendSetOperations: (operations: Schemas['SetOpsRequest']['operations']) =>
    api.request<Schemas['SetOpsResponse']>('POST', `${V1}/workouts/sets`, { body: { operations } }),
  completeWorkout: (id: string, body: Schemas['CompleteWorkoutRequest']) =>
    api.request<Schemas['WorkoutSession']>('POST', `${V1}/workouts/${id}/complete`, { body }),
  // The list parameter repeats, which the query helper cannot express, so it is built here (ids are UUIDs).
  lastPerformance: (ids: string[]) =>
    api.request<Schemas['LastPerformance'][]>(
      'GET',
      `${V1}/workouts/last-performance?${ids.map((id) => `exercise_ids=${id}`).join('&')}`,
    ),

  // Repeated list parameter, built by hand as for lastPerformance (ids are UUIDs).
  recommendations: (ids: string[]) =>
    api.request<Recommendation[]>(
      'GET',
      `${V1}/progression/recommendations?${ids.map((id) => `exercise_id=${id}`).join('&')}`,
    ),
  records: (query: { workout_session_id?: string; exercise_id?: string } = {}) =>
    api.request<PersonalRecord[]>('GET', `${V1}/progression/records`, { query }),
  strength: (exerciseId: string, weeks = 12) =>
    api.request<Schemas['StrengthSeries']>('GET', `${V1}/analytics/strength`, {
      query: { exercise_id: exerciseId, weeks },
    }),
  volume: (weeks = 8) =>
    api.request<Schemas['VolumeSeries'][]>('GET', `${V1}/analytics/volume`, { query: { weeks } }),
  consistency: (weeks = 8) =>
    api.request<Schemas['Consistency']>('GET', `${V1}/analytics/consistency`, { query: { weeks } }),
  saveReadiness: (body: Omit<RecoveryLogInput, 'timezone'>) =>
    api.request<Schemas['RecoveryLog']>('PUT', `${V1}/recovery/logs/${localDate()}`, {
      body: { ...body, timezone: deviceTimezone() },
    }),
  recoveryLogs: (limit = 14) =>
    api.request<Schemas['Page_RecoveryLog_']>('GET', `${V1}/recovery/logs`, { query: { limit } }),
  recoverySummary: () => api.request<Schemas['RecoverySummary']>('GET', `${V1}/recovery/summary`),

  // --- Nutrition (M6) and food (M7) -------------------------------------------------------
  calculate: (body: Schemas['CalculateRequest']) =>
    api.request<Schemas['CalculateResponse']>('POST', `${V1}/nutrition/calculate`, { body }),
  setGoal: (body: Omit<Schemas['GoalRequest'], 'starts_on'>) =>
    api.request<Goal>('POST', `${V1}/nutrition/goals`, { body: { ...body, starts_on: localDate() } }),
  goal: () => api.request<Goal | null>('GET', `${V1}/nutrition/goals/current`),
  macros: (date = localDate()) =>
    api.request<Schemas['MacrosToday']>('GET', `${V1}/nutrition/macros`, { query: { local_date: date } }),
  maintenance: () => api.request<Maintenance>('GET', `${V1}/nutrition/maintenance`),
  decideMaintenance: (id: string, decision: 'approve' | 'ignore') =>
    api.request<Maintenance>('POST', `${V1}/nutrition/maintenance/${id}/decision`, { body: { decision } }),
  weights: (limit = 60) =>
    api.request<Schemas['Page_WeightLog_']>('GET', `${V1}/nutrition/weight-log`, { query: { limit } }),
  habits: () => api.request<HabitTarget[]>('GET', `${V1}/nutrition/habits`),
  logHabit: (habit: HabitTarget['habit'], value: number) =>
    api.request<void>('PUT', `${V1}/nutrition/habits/log`, {
      body: { local_date: localDate(), habit, value, source: 'user_entered' },
    }),
  foodDay: (date = localDate()) =>
    api.request<DayLog>('GET', `${V1}/nutrition/food-log`, { query: { local_date: date } }),
  logFood: (body: Schemas['FoodLogInput']) => api.request<FoodLog>('POST', `${V1}/nutrition/food-log`, { body }),
  deleteFoodLog: (id: string) => api.request<void>('DELETE', `${V1}/nutrition/food-log/${id}`),
  setDayComplete: (complete: boolean, date = localDate()) =>
    api.request<void>('PUT', `${V1}/nutrition/days/${date}`, {
      body: { timezone: deviceTimezone(), complete_logged_day: complete },
    }),
  searchFoods: (q: string) =>
    api.request<Schemas['Page_FoodSummary_']>('GET', `${V1}/foods/search`, { query: { q, limit: 30 } }),
  recentFoods: () => api.request<Schemas['RecentFood'][]>('GET', `${V1}/foods/recent`),
  barcode: (code: string) => api.request<Food>('GET', `${V1}/foods/barcode/${encodeURIComponent(code)}`),
  food: (id: string) => api.request<Food>('GET', `${V1}/foods/${id}`),
  createFood: (body: Schemas['FoodCreate']) => api.request<Food>('POST', `${V1}/foods`, { body }),
  recipes: async () => (await api.request<Schemas['Page_Recipe_']>('GET', `${V1}/recipes`)).items,
  createRecipe: (body: Schemas['RecipeWrite']) => api.request<Recipe>('POST', `${V1}/recipes`, { body }),
  savedMeals: () => api.request<SavedMeal[]>('GET', `${V1}/meals/saved`),
  saveMeal: (body: Schemas['SavedMealWrite']) => api.request<SavedMeal>('POST', `${V1}/meals/saved`, { body }),
  dietPlan: () => api.request<DietPlan | null>('GET', `${V1}/nutrition/diet-plans/current`),
  generatePlan: (body: DietPlanRequest) =>
    api.request<DietPlan>('POST', `${V1}/nutrition/diet-plans/generate`, { body }),
  activatePlan: (id: string) => api.request<DietPlan>('POST', `${V1}/nutrition/diet-plans/${id}/activate`),
  swaps: (planId: string, itemId: string) =>
    api.request<Schemas['SwapOption'][]>('GET', `${V1}/nutrition/diet-plans/${planId}/items/${itemId}/swaps`),
  editPlanItem: (planId: string, itemId: string, body: Schemas['DietPlanItemUpdate']) =>
    api.request<DietPlan>('PATCH', `${V1}/nutrition/diet-plans/${planId}/items/${itemId}`, { body }),
  shoppingList: (planId: string) =>
    api.request<Schemas['ShoppingItem'][]>('GET', `${V1}/nutrition/diet-plans/${planId}/shopping-list`),

  coachStatus: () => api.request<Schemas['CoachStatus']>('GET', `${V1}/coach/status`),
  coachPlan: () => api.request<Insight[]>('GET', `${V1}/coach/recommendations`),
  coachActions: () => api.request<PendingAction[]>('GET', `${V1}/coach/actions`),
  askCoach: (message: string, conversationId: string | null) =>
    api.request<Schemas['ChatResponse']>('POST', `${V1}/coach/chat`, {
      body: { message, conversation_id: conversationId },
    }),
  decideAction: (id: string, confirm: boolean) =>
    api.request<PendingAction>('POST', `${V1}/coach/actions/${id}/${confirm ? 'confirm' : 'decline'}`),

  startExport: () => api.request<ExportJob>('POST', `${V1}/users/me/export`),
  exportStatus: (jobId: string) => api.request<ExportJob>('GET', `${V1}/users/me/export/${jobId}`),
};

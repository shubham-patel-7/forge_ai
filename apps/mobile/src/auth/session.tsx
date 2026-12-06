import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Alert, Platform } from 'react-native';

import { ApiError, NetworkError } from '@/api/client';
import { api, forge, lastUser, onSessionEnded, rememberUser, type Preferences, type Profile } from '@/api/forge';
import { flush, hasLiveWorkout, pendingChanges, startWorkoutRuntime, stopWorkoutRuntime } from '@/workout/runtime';

/**
 * Where the person is in the app:
 *   loading      checking the stored session
 *   signedOut    no session
 *   onboarding   signed in, profile not completed yet
 *   ready        signed in with a profile
 *   unreachable  a session exists but the server cannot be reached; nothing is assumed
 *   offline      as unreachable, but a workout is unfinished on this phone, so it can go on
 */
export type Phase = 'loading' | 'signedOut' | 'onboarding' | 'ready' | 'unreachable' | 'offline';

interface SessionValue {
  phase: Phase;
  profile: Profile | null;
  preferences: Preferences | null;
  /** What registration stored, available while onboarding is unfinished. */
  registered: Registered | null;
  /** Re-read the session from the server (after sign-in, onboarding or a profile edit). */
  reload: () => Promise<void>;
  setPreferences: (next: Preferences) => void;
  signOut: () => Promise<void>;
}

export interface Registered {
  date_of_birth: string;
  timezone: string;
}

const SessionContext = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Phase>('loading');
  const [profile, setProfile] = useState<Profile | null>(null);
  const [preferences, setPreferences] = useState<Preferences | null>(null);
  const [registered, setRegistered] = useState<Registered | null>(null);

  const reload = useCallback(async () => {
    if (!(await api.hasSession())) {
      setProfile(null);
      setPreferences(null);
      setPhase('signedOut');
      return;
    }
    try {
      const me = await forge.me();
      await rememberUser(me.id);
      await startWorkoutRuntime(me.id);
      const prefs = await forge.preferences();
      setPreferences(prefs);
      try {
        setProfile(await forge.profile());
        setPhase('ready');
      } catch (error) {
        if (error instanceof ApiError && error.code === 'profile_not_found') {
          setRegistered(error.details as Registered);
          setProfile(null);
          setPhase('onboarding');
          return;
        }
        throw error;
      }
    } catch (error) {
      if (error instanceof NetworkError) {
        const id = await lastUser();
        if (id) await startWorkoutRuntime(id);
        setPhase(id && hasLiveWorkout() ? 'offline' : 'unreachable');
      } else if (error instanceof ApiError && error.status === 401) setPhase('signedOut');
      else setPhase('unreachable');
    }
  }, []);

  useEffect(() => {
    onSessionEnded(() => {
      stopWorkoutRuntime();
      setProfile(null);
      setPreferences(null);
      setPhase('signedOut');
    });
    let active = true;
    void (async () => {
      if (active) await reload();
    })();
    return () => {
      active = false;
    };
  }, [reload]);

  const signOut = useCallback(async () => {
    try {
      await forge.logout();
    } catch {
      // The local session is cleared either way; the server copy expires on its own.
    }
    stopWorkoutRuntime();
    setProfile(null);
    setPreferences(null);
    setPhase('signedOut');
  }, []);

  const value = useMemo(
    () => ({ phase, profile, preferences, registered, reload, setPreferences, signOut }),
    [phase, profile, preferences, registered, reload, signOut],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession must be used inside SessionProvider');
  return value;
}

/** Sign out, but say so first when workout changes have not reached the server yet. */
export function useSignOut(): () => void {
  const { signOut } = useSession();
  return useCallback(() => {
    const pending = pendingChanges();
    if (pending === 0 || Platform.OS === 'web') {
      void signOut();
      return;
    }
    Alert.alert(
      'Workout changes not sent yet',
      `${pending} ${pending === 1 ? 'change is' : 'changes are'} only on this phone. They stay here and are sent the next time you sign in on this phone.`,
      [
        { text: 'Try sending now', onPress: () => void flush() },
        { text: 'Sign out anyway', style: 'destructive', onPress: () => void signOut() },
        { text: 'Cancel', style: 'cancel' },
      ],
    );
  }, [signOut]);
}

/** A message a person can act on, whatever went wrong. */
export function describeError(error: unknown): string {
  if (error instanceof NetworkError) {
    return 'Can’t reach the server. Check your connection and try again.';
  }
  if (error instanceof ApiError) {
    if (error.code === 'validation_error') return 'Please check what you entered and try again.';
    if (error.code === 'rate_limited') return 'Too many attempts. Please wait a few minutes and try again.';
    return error.message;
  }
  return 'Something went wrong. Please try again.';
}

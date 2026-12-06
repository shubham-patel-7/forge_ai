import type { Schemas } from '@forge/api-client';
import { useCallback, useEffect, useState } from 'react';

export type Health = Schemas['Health'];

export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(
  /\/$/,
  '',
);

const TIMEOUT_MS = 4000;

export type HealthState =
  | { status: 'loading' }
  | { status: 'online'; health: Health; checkedAt: Date }
  | { status: 'offline'; reason: string; checkedAt: Date };

async function fetchHealth(): Promise<Health> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(`${API_URL}/health`, { signal: controller.signal });
    if (!response.ok) {
      throw new Error(`The server answered ${response.status}`);
    }
    return (await response.json()) as Health;
  } finally {
    clearTimeout(timer);
  }
}

/** One check that always resolves: a failure is a state, not an exception. */
async function probe(): Promise<HealthState> {
  try {
    const health = await fetchHealth();
    return { status: 'online', health, checkedAt: new Date() };
  } catch (error) {
    const aborted = error instanceof Error && error.name === 'AbortError';
    return {
      status: 'offline',
      reason: aborted ? 'No answer within 4 seconds' : 'Could not reach the server',
      checkedAt: new Date(),
    };
  }
}

/** Live status of the FORGE API. Nothing is cached or assumed: offline means offline. */
export function useHealth() {
  const [state, setState] = useState<HealthState>({ status: 'loading' });
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    let active = true;
    void probe().then((next) => {
      if (active) setState(next);
    });
    return () => {
      active = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setState(await probe());
    setRefreshing(false);
  }, []);

  return { state, refreshing, refresh };
}

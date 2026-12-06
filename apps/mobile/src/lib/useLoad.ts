import { useCallback, useEffect, useRef, useState } from 'react';

import { describeError } from '@/auth/session';

interface Load<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  refreshing: boolean;
  reload: () => Promise<void>;
}

/** Loads something from the API once, and again on demand. A failure is a state, not a crash. */
export function useLoad<T>(loader: () => Promise<T>): Load<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const latest = useRef(loader);
  const mounted = useRef(true);

  // Keep the newest loader without making `run` change identity on every render.
  useEffect(() => {
    latest.current = loader;
  });

  const run = useCallback(async () => {
    try {
      const result = await latest.current();
      if (!mounted.current) return;
      setData(result);
      setError(null);
    } catch (caught) {
      if (mounted.current) setError(describeError(caught));
    } finally {
      if (mounted.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void run();
    return () => {
      mounted.current = false;
    };
  }, [run]);

  const reload = useCallback(async () => {
    setRefreshing(true);
    await run();
  }, [run]);

  return { data, error, loading, refreshing, reload };
}

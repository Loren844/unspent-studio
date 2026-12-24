"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { toApiError, type ApiError } from "@/lib/api";

export interface Resource<T> {
  /** Stays available while it is being refreshed, and when a refresh fails. */
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => Promise<void>;
  replace: (data: T) => void;
}

/** Loads something from the studio. `load` must keep its identity between renders. */
export function useResource<T>(load: () => Promise<T>): Resource<T> {
  const [state, setState] = useState<Pick<Resource<T>, "data" | "error" | "loading">>({
    data: null,
    error: null,
    loading: true,
  });
  const lastRun = useRef(0);

  const fetchLatest = useCallback(async () => {
    const run = ++lastRun.current;
    try {
      const data = await load();
      if (run === lastRun.current) setState({ data, error: null, loading: false });
    } catch (failure) {
      if (run !== lastRun.current) return;
      setState(({ data }) => ({ data, error: toApiError(failure), loading: false }));
    }
  }, [load]);

  const reload = useCallback(() => {
    setState((current) => ({ ...current, loading: true }));
    return fetchLatest();
  }, [fetchLatest]);

  const replace = useCallback((data: T) => {
    lastRun.current += 1;
    setState({ data, error: null, loading: false });
  }, []);

  useEffect(() => {
    void fetchLatest();
  }, [fetchLatest]);

  return useMemo(() => ({ ...state, reload, replace }), [state, reload, replace]);
}

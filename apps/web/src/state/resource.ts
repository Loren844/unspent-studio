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

interface Settled<T> {
  data: T | null;
  error: ApiError | null;
  /** What the data answers. It is out of date as soon as something else is asked for. */
  load: (() => Promise<T>) | null;
  version: string | undefined;
}

/**
 * Loads something from the studio, and again whenever `load` or `version` changes.
 * `load` must keep its identity between renders.
 */
export function useResource<T>(load: () => Promise<T>, version?: string): Resource<T> {
  const [settled, setSettled] = useState<Settled<T>>({
    data: null,
    error: null,
    load: null,
    version,
  });
  const [reloading, setReloading] = useState(false);
  const lastRun = useRef(0);

  const fetchLatest = useCallback(async () => {
    const run = ++lastRun.current;
    let result: { data: T; error: null } | { error: ApiError };
    try {
      result = { data: await load(), error: null };
    } catch (failure) {
      result = { error: toApiError(failure) };
    }
    if (run !== lastRun.current) return;
    setSettled((previous) => ({ ...previous, ...result, load, version }));
    setReloading(false);
  }, [load, version]);

  const reload = useCallback(() => {
    setReloading(true);
    return fetchLatest();
  }, [fetchLatest]);

  const replace = useCallback(
    (data: T) => {
      lastRun.current += 1;
      setSettled({ data, error: null, load, version });
      setReloading(false);
    },
    [load, version],
  );

  useEffect(() => {
    void fetchLatest();
  }, [fetchLatest]);

  const loading = reloading || settled.load !== load || settled.version !== version;
  return useMemo(
    () => ({ data: settled.data, error: settled.error, loading, reload, replace }),
    [settled, loading, reload, replace],
  );
}

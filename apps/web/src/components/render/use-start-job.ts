"use client";

import { useState } from "react";

import { toApiError, type ApiError } from "@/lib/api";
import type { Job } from "@/lib/api-types";
import { useProject } from "@/state/project";

/** Starts a job and shows it at once, without waiting for the first live update. */
export function useStartJob() {
  const { receiveJob } = useProject();
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function start(request: () => Promise<Job>) {
    setStarting(true);
    setError(null);
    try {
      receiveJob(await request());
    } catch (failure) {
      setError(toApiError(failure));
    } finally {
      setStarting(false);
    }
  }

  return { start, starting, error };
}

"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Progress } from "@/components/ui/progress";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { Job, SessionReport } from "@/lib/api-types";
import { units } from "@/lib/format";
import { useProject } from "@/state/project";

export function RunningJob({ job }: { job: Job }) {
  const { id } = useProject();
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const { session } = job;

  async function cancel() {
    setCancelling(true);
    setError(null);
    try {
      await api.cancelJob(id, job.id);
    } catch (failure) {
      setError(toApiError(failure));
      setCancelling(false);
    }
  }

  return (
    <div className="grid gap-3">
      <p role="status" className="flex flex-wrap justify-between gap-x-4">
        <span>{cancelling ? "Cancelling" : job.message}</span>
        <span className="text-muted-foreground">
          {job.completed} of {job.total}
        </span>
      </p>
      <Progress value={job.progress} label={job.message} />
      {session && <p className="text-sm text-muted-foreground">{describeSession(session)}</p>}
      {error && <Notice tone="problem" title={error.message} detail={error.hint} />}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button variant="outline" disabled={cancelling} onClick={() => void cancel()}>
          {cancelling ? "Cancelling" : "Cancel"}
        </Button>
        <p className="text-sm text-muted-foreground">
          {session ? "Releases the machine first. " : ""}Finished files are kept.
        </p>
      </div>
    </div>
  );
}

function describeSession({ simulated, gpu, units_used, max_units }: SessionReport): string {
  if (simulated) return `Simulated ${gpu}. Nothing is spent.`;
  return `${gpu}. ${units(units_used)} units used, stops at ${units(max_units)}.`;
}

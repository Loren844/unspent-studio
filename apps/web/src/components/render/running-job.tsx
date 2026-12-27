"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Progress } from "@/components/ui/progress";
import { api, toApiError, type ApiError } from "@/lib/api";
import type { Job, SessionReport } from "@/lib/api-types";
import { minutes, units } from "@/lib/format";
import { clock, describeWait } from "@/lib/waits";
import { useNow } from "@/state/now";
import { useProject } from "@/state/project";

export function RunningJob({ job }: { job: Job }) {
  const { id } = useProject();
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const now = useNow();
  const { session } = job;
  const wait = session && !session.simulated ? describeWait(job.message) : null;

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
      <div className="grid gap-1 text-sm text-muted-foreground">
        {wait && <p>{wait}</p>}
        {/* Outside the status above: a clock must not be read out every second. */}
        <p>
          Running for {clock(job.started_at, now)}
          {session?.expected_minutes && !session.simulated
            ? `, expected to take ${minutes(session.expected_minutes)} in all.`
            : "."}
        </p>
        {session && <p>{describeSession(session)}</p>}
      </div>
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

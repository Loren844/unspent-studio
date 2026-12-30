"use client";

import type { Job, JobKind, JobState } from "@/lib/api-types";
import { isRunning } from "@/lib/events";
import { timeAgo, units } from "@/lib/format";
import { useProject } from "@/state/project";

const KINDS: Record<JobKind, string> = {
  voice: "Narration",
  keyframes: "Keyframes",
  videos: "Clips",
  assemble: "Assembly",
  mesh3d: "3D model",
};

const STATES: Record<JobState, string> = {
  running: "Running",
  done: "Finished",
  failed: "Failed",
  cancelled: "Cancelled",
  interrupted: "Interrupted",
};

/** What each run used, and whether its machine is confirmed gone. */
export function RunHistory() {
  const { jobs } = useProject();
  const finished = jobs.filter((job) => !isRunning(job));
  if (finished.length === 0) return null;
  return (
    <section aria-labelledby="history" className="grid gap-3 pt-4">
      <h2 id="history" className="font-medium">
        Earlier runs
      </h2>
      <ul className="grid gap-3 text-sm">
        {finished.map((job) => (
          <li key={job.id} className="grid gap-x-4 sm:grid-cols-[6rem_minmax(0,1fr)_auto]">
            <span>{KINDS[job.kind]}</span>
            <span className="text-muted-foreground">{describeRun(job)}</span>
            <span className="text-muted-foreground">{timeAgo(job.started_at)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function describeRun({ state, message, session }: Job): string {
  const outcome = state === "done" ? message : `${STATES[state]}.`;
  if (!session) return outcome;
  const spent = session.simulated
    ? `Simulated ${session.gpu}, nothing spent.`
    : `${units(session.units_used)} units on ${session.gpu}.`;
  return `${outcome} ${spent} ${session.stopped ? "Machine stopped." : "Stop not confirmed."}`;
}

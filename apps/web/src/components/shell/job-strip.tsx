"use client";

import Link from "next/link";

import { Progress } from "@/components/ui/progress";
import { isRunning } from "@/lib/events";
import { routes } from "@/lib/routes";
import { useProject } from "@/state/project";

/** Keeps a running job in sight on the pages that do not show it in full. */
export function JobStrip() {
  const { id, jobs } = useProject();
  const job = jobs.find(isRunning);
  if (!job) return null;
  return (
    <div className="flex items-center gap-4 border-b bg-card px-4 py-2 lg:px-5">
      <p className="min-w-0 truncate">{job.message}</p>
      <div className="min-w-16 flex-1">
        <Progress value={job.progress} label={job.message} />
      </div>
      <Link href={routes.render(id)} className="shrink-0 underline underline-offset-4">
        Follow it
      </Link>
    </div>
  );
}

"use client";

import Link from "next/link";

import { Progress } from "@/components/ui/progress";
import { isRunning } from "@/lib/events";
import { timeOfDay } from "@/lib/format";
import { routes } from "@/lib/routes";
import { useProject } from "@/state/project";

/** Keeps a running job in sight on the pages that do not show it in full. */
export function JobStrip() {
  const { id, jobs, video } = useProject();
  const job = jobs.find(isRunning);
  const nextTry = video?.state === "running" ? video.next_try_at : null;
  if (!job && !nextTry) return null;
  return (
    <div className="flex items-center gap-4 border-b bg-card px-4 py-2 lg:px-5">
      <p className="min-w-0 truncate">
        {job ? job.message : `Waiting for a GPU. Next try at ${timeOfDay(nextTry ?? "")}`}
      </p>
      <div className="min-w-16 flex-1">
        {job && <Progress value={job.progress} label={job.message} />}
      </div>
      <Link href={routes.render(id)} className="shrink-0 underline underline-offset-4">
        Follow it
      </Link>
    </div>
  );
}

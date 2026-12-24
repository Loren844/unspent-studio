"use client";

import { Check } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { LocalStep } from "@/components/render/local-step";
import { QuotePanel } from "@/components/render/quote-panel";
import { RunFailure } from "@/components/render/run-failure";
import { RunningJob } from "@/components/render/running-job";
import { Button } from "@/components/ui/button";
import type { Project } from "@/lib/api-types";
import { cn } from "@/lib/cn";
import { isRunning } from "@/lib/events";
import { plural } from "@/lib/format";
import { routes } from "@/lib/routes";
import { JOB_OF_STEP, type Step, type StepId } from "@/lib/steps";
import { useProject } from "@/state/project";

const TITLES: Record<StepId, string> = {
  narration: "Record the narration",
  keyframes: "Render the keyframes",
  review: "Review the keyframes",
  clips: "Render the clips",
  export: "Assemble the video",
};

export function StepItem({ step, number }: { step: Step; number: number }) {
  const { state, id, done, total } = step;
  const isCurrent = state === "next" || state === "running" || state === "blocked";
  return (
    <li
      aria-current={isCurrent ? "step" : undefined}
      className="grid grid-cols-[2.25rem_minmax(0,1fr)] border-t py-4 last:border-b"
    >
      <span
        aria-hidden
        className={cn(
          "text-2xl leading-8 font-slate",
          isCurrent ? "text-primary" : "text-muted-foreground",
        )}
      >
        {state === "done" ? <Check className="mt-1.5 size-5" /> : number}
      </span>
      <div className="grid gap-4">
        <div className="flex items-baseline justify-between gap-4">
          <h2
            className={cn(
              "text-xl leading-8 font-slate",
              state === "waiting" && "text-muted-foreground",
            )}
          >
            {TITLES[id]}
          </h2>
          <p className="shrink-0 text-sm text-muted-foreground">
            {state === "done" ? "Done" : total > 1 || done > 0 ? `${done} of ${total}` : null}
          </p>
        </div>
        {isCurrent && <CurrentStep step={step} />}
      </div>
    </li>
  );
}

function CurrentStep({ step }: { step: Step }) {
  const { id: projectId, view, jobs } = useProject();
  const { id, state, problem, done, total } = step;
  const kind = id === "review" ? null : JOB_OF_STEP[id];
  const lastRun = jobs.find((job) => job.kind === kind);

  if (state === "running" && lastRun && isRunning(lastRun)) return <RunningJob job={lastRun} />;
  if (problem) {
    return (
      <div className="grid justify-items-start gap-3">
        <p>{problem.message}</p>
        <Button asChild>
          <Link href={routes.storyboard(projectId, problem.sceneId)}>Open the storyboard</Link>
        </Button>
      </div>
    );
  }
  return (
    <>
      {lastRun && <RunFailure job={lastRun} />}
      {id === "narration" && (
        <LocalStep kind="voice" action={`Record ${plural(total - done, "scene")}`}>
          Runs on this computer and uses no units.
        </LocalStep>
      )}
      {(id === "keyframes" || id === "clips") && (
        <QuotePanel kind={id === "keyframes" ? "keyframes" : "videos"} />
      )}
      {id === "review" && <ReviewStep waiting={total - done} />}
      {id === "export" && (
        <LocalStep kind="assemble" action="Assemble the video">
          {describeAssembly(view.project)}
        </LocalStep>
      )}
    </>
  );
}

function ReviewStep({ waiting }: { waiting: number }) {
  const { id, view } = useProject();
  const first = view.project.scenes.find(({ image }) => image.review !== "approved");
  return (
    <div className="grid justify-items-start gap-3">
      <p>
        {waiting === 1 ? "One keyframe waits" : `${waiting} keyframes wait`} for your decision. Only
        approved ones become clips, which cost far more to render.
      </p>
      <Button asChild>
        <Link href={routes.storyboard(id, first?.id)}>Review keyframes</Link>
      </Button>
    </div>
  );
}

function describeAssembly({ captions, music }: Project): ReactNode {
  const parts = [captions === "off" ? "no captions" : `${captions} captions`];
  parts.push(music ? "your music track" : "no music");
  return `Runs on this computer and uses no units. With ${parts.join(" and ")}.`;
}
